"""VALHOLO test suite — every claim in the README maps to a test here."""
import os, sys, tempfile, unittest
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from valholo.holography import (demo_target, gerchberg_saxton, propagate,
                                correlation, encode_phase, decode_phase,
                                rgb_holograms, zernike_phase, wrap_phase)
from valholo.hal import SimSLM, SimCamera, SimIMU, LaserSafety, detect_capabilities
from valholo.runtime_bus import RuntimeBus
from valholo.tracking import PoseTracker, AnchorManager, lucas_kanade
from valholo.interferometry import carrier_track, find_carrier, PIController
from valholo.neural import MiniCCNN, BenchProxy
from valholo.calibration import run_citl, ModelStore, estimate_crosstalk
from valholo.scheduler import field_budget, frame_schedule, encode_packet, decode_packet


class TestHolography(unittest.TestCase):
    def test_gs_reconstructs_target(self):
        target = demo_target((128, 128), "ring")
        phase, hist = gerchberg_saxton(target, 8e-6, 532e-9, 0.15, iterations=40)
        recon = np.abs(propagate(np.exp(1j * phase), 8e-6, 532e-9, 0.15))
        self.assertGreater(correlation(recon, target), 0.85)
        self.assertGreater(hist[-1], hist[0])

    def test_propagation_roundtrip_energy(self):
        field = demo_target((64, 64), "disc").astype(complex)
        back = propagate(propagate(field, 8e-6, 532e-9, 0.1), 8e-6, 532e-9, -0.1)
        self.assertGreater(correlation(np.abs(back), np.abs(field)), 0.9)

    def test_encode_decode_lut(self):
        slm = SimSLM()
        phase = np.linspace(0, slm.phase_range, 500)
        gray = encode_phase(phase, bits=8, phase_range=slm.phase_range, lut=slm.lut)
        back = decode_phase(gray, bits=8, phase_range=slm.phase_range, lut=slm.lut)
        self.assertLess(np.abs(back - phase).max(), 0.05)

    def test_rgb_channels(self):
        t = demo_target((96, 96), "ring")
        rgb = rgb_holograms(np.stack([t, t, t], axis=2), 8e-6, 0.15, iterations=20)
        for ch in ("red", "green", "blue"):
            self.assertGreater(rgb[ch]["correlation"], 0.7, ch)
            self.assertEqual(rgb[ch]["gray"].dtype, np.uint8)

    def test_aberration_precompensation_helps(self):
        target = demo_target((128, 128), "ring")
        aberr = zernike_phase((128, 128), {"defocus": 1.2, "astig_x": 0.8})
        phase_raw, _ = gerchberg_saxton(target, 8e-6, 532e-9, 0.15, iterations=30)
        phase_comp, _ = gerchberg_saxton(target, 8e-6, 532e-9, 0.15, iterations=30,
                                         aberration_phase=aberr)
        def corr_with_aberr(p):
            recon = np.abs(propagate(np.exp(1j * (p + aberr)), 8e-6, 532e-9, 0.15))
            return correlation(recon, target)
        self.assertGreater(corr_with_aberr(phase_comp), corr_with_aberr(phase_raw))


class TestSafetyAndHAL(unittest.TestCase):
    def test_laser_never_auto_arms(self):
        s = LaserSafety()
        self.assertFalse(s.open_shutter())
        self.assertFalse(s.arm(operator_confirmed=True))   # containment unknown
        s.containment_closed = s.interlock_ok = True
        self.assertFalse(s.arm(operator_confirmed=False))  # no operator confirm
        self.assertTrue(s.arm(operator_confirmed=True))
        self.assertTrue(s.open_shutter())
        s.emergency_stop()
        self.assertFalse(s.emitting)

    def test_capability_probe_honest(self):
        caps = detect_capabilities()
        self.assertIn("v4l2_devices", caps)
        self.assertFalse(caps["slm_attached"]["present"])  # never faked


class TestTrackingBus(unittest.TestCase):
    def test_imu_pose_and_anchor(self):
        imu, tracker = SimIMU(), PoseTracker()
        pose = None
        for i in range(400):
            pose = tracker.update(imu.sample(i / 200))
        self.assertGreater(pose["confidence"], 0.5)
        self.assertAlmostEqual(np.linalg.norm(pose["quaternion_wxyz"]), 1.0, places=6)
        anchors = AnchorManager()
        anchors.add("h", [0, 0, 0.4])
        self.assertGreater(anchors.to_hologram("h", pose)["depth_m"], 0)

    def test_lucas_kanade_tracks_shift(self):
        cam = SimCamera(shape=(128, 128))
        prev = cam.tracking_frame(0.0)
        curr = np.roll(prev, 2, axis=1)
        pts, ok = lucas_kanade(prev, curr, [(64, 64), (40, 40)])
        self.assertTrue(ok.any())
        self.assertAlmostEqual(pts[0][0] - 64, 2.0, delta=1.0)

    def test_bus_bounded_drops_counted(self):
        bus = RuntimeBus(capacities={"imu": 4})
        for i in range(10):
            bus.publish("imu", i)
        health = bus.health()["imu"]
        self.assertEqual(health["depth"], 4)
        self.assertEqual(health["dropped"], 6)
        self.assertEqual(bus.latest("imu").payload, 9)


class TestInterferometry(unittest.TestCase):
    def test_carrier_found_and_tracked(self):
        cam = SimCamera(shape=(256, 256))
        img = cam.interferogram(np.zeros((256, 256)), carrier=(0.18, 0.05))
        carrier, _ = find_carrier(img)
        self.assertAlmostEqual(abs(carrier[0]), 0.18, delta=0.02)
        tr = carrier_track(img, carrier)
        self.assertTrue(tr["ok"])
        self.assertGreater(tr["visibility"], 0.3)

    def test_pi_refuses_unreliable_measurement(self):
        pi = PIController()
        out = pi.update([1.0, 1.0], confidence=0.01)
        self.assertTrue(np.allclose(out, 0))
        self.assertEqual(pi.rejected, 1)
        out = pi.update([0.5, 0.0], confidence=0.9)
        self.assertLess(out[0], 0)  # corrects against error


class TestNeuralAndCITL(unittest.TestCase):
    def test_mini_ccnn_produces_phase(self):
        net = MiniCCNN()
        target = demo_target((128, 128), "ring")
        phase, corr = net.reconstruct(target, 8e-6, 532e-9, 0.15)
        self.assertEqual(phase.shape, target.shape)
        self.assertTrue(np.all(np.abs(phase) <= np.pi + 1e-9))
        self.assertGreater(corr, 0.3)  # untrained: architecture check, not quality claim

    def test_citl_reduces_loss_and_gates_promotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ModelStore(tmp)
            result = run_citl(SimSLM(shape=(96, 96)), SimCamera(shape=(96, 96)),
                              shape=(96, 96), n_train=16, n_val=6, steps=15,
                              true_aberration={"defocus": 0.9, "tip": 0.4},
                              store=store)
            self.assertLess(result["loss_after"], result["loss_before"])
            self.assertTrue(result["promoted"])
            # a worse candidate must NOT replace the validated model
            worse = store.propose({"coeffs": {}}, validation_loss=999.0)
            self.assertFalse(store.promote_if_better(worse))
            self.assertEqual(store.active_model()["version"], result["version"])

    def test_crosstalk_estimate(self):
        rng = np.random.default_rng(0)
        cmd = rng.uniform(-1, 1, (64, 64))
        blur = (np.roll(cmd, 1, 0) + np.roll(cmd, -1, 0)
                + np.roll(cmd, 1, 1) + np.roll(cmd, -1, 1)) / 4
        measured = 0.9 * cmd + 0.1 * blur
        self.assertAlmostEqual(estimate_crosstalk(cmd, measured), 0.1, delta=0.03)


class TestScheduler(unittest.TestCase):
    def test_field_budget_honest(self):
        slow = field_budget(slm_settle_ms=8.0, transfer_ms=1.0)
        self.assertFalse(slow["feasible"])
        self.assertLess(slow["achievable_rgb_hz"], 60)
        fast = field_budget(slm_settle_ms=2.0, transfer_ms=0.5)
        self.assertTrue(fast["feasible"])

    def test_schedule_and_packet_roundtrip(self):
        sched = frame_schedule(60, fields=6)
        self.assertEqual([c for _, c in sched],
                         ["red", "green", "blue", "red", "green", "blue"])
        gray = np.arange(256, dtype=np.uint8).reshape(16, 16)
        pkt = encode_packet("green", gray, seq=42)
        back = decode_packet(pkt)
        self.assertEqual(back["channel"], "green")
        self.assertTrue(np.array_equal(back["gray"], gray))
        bad = bytearray(pkt); bad[20] ^= 0xFF
        with self.assertRaises(ValueError):
            decode_packet(bytes(bad))


if __name__ == "__main__":
    unittest.main(verbosity=2)
