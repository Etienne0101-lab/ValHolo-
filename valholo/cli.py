"""VALHOLO command line: diagnose / demo / hologram / align / benchmark / serve.

Simulation mode is the default and is labelled in every output. Physical
mode requires validated hardware backends (documentation/HARDWARE.md) and
refuses to claim physical output it cannot verify.
"""
from __future__ import annotations
import argparse, json, os, sys, time
import numpy as np

from . import __version__
from .hal import detect_capabilities, SimSLM, SimCamera, SimIMU, LaserSafety
from .holography import (demo_target, gerchberg_saxton, propagate, correlation,
                         rgb_holograms, encode_phase, diffraction_efficiency,
                         WAVELENGTHS)
from .runtime_bus import RuntimeBus
from .tracking import PoseTracker, AnchorManager
from .interferometry import carrier_track, find_carrier, PIController
from .scheduler import field_budget, frame_schedule


def _write_pgm(path, img):
    img = np.asarray(img, float)
    img = (255 * (img - img.min()) / (img.max() - img.min() + 1e-12)).astype(np.uint8)
    with open(path, "wb") as f:
        f.write(f"P5\n{img.shape[1]} {img.shape[0]}\n255\n".encode())
        f.write(img.tobytes())


def cmd_diagnose(_args):
    caps = detect_capabilities()
    print(f"VALHOLO {__version__} — capability probe (this machine)")
    for name, c in caps.items():
        print(f"  {'YES' if c['present'] else ' no'}  {name:24s} {c['evidence']}")
    print("\nMode: SIMULATION (no validated SLM/laser backend bound).")
    print("Laser safety: shutter closed, never auto-arms. See documentation/SAFETY.md")
    return 0


def cmd_demo(args):
    """End-to-end simulated closed loop: track -> hologram -> SLM -> measure
    -> carrier-track -> correct -> report. All values measured, labelled."""
    shape = (args.size, args.size)
    pitch, z = 8e-6, 0.15
    bus = RuntimeBus()
    slm, cam, imu = SimSLM(shape=shape), SimCamera(shape=shape), SimIMU()
    tracker, anchors = PoseTracker(), AnchorManager()
    anchors.add("hologram", [0.0, 0.0, 0.4])
    safety = LaserSafety()
    assert not safety.emitting and not safety.open_shutter(), "safety invariant"

    # tracking loop (simulated IMU at 200 Hz for 2 s)
    pose = None
    for i in range(400):
        sample = imu.sample(i / 200)
        bus.publish("imu", sample, t_mono=sample["t"])
        pose = tracker.update(sample)
    bus.publish("pose", pose)
    anchor = anchors.to_hologram("hologram", pose)

    # RGB hologram generation (classical reference backend)
    target = demo_target(shape, "ring")
    rgb_target = np.stack([target, np.roll(target, 6, axis=1),
                           np.roll(target, -6, axis=0)], axis=2)
    t0 = time.perf_counter()
    rgb = rgb_holograms(rgb_target, pitch, z, iterations=args.iterations)
    gen_ms = (time.perf_counter() - t0) * 1e3

    # display on simulated SLM + interferometric measurement (green channel)
    gray = rgb["green"]["gray"]
    bus.publish("slm.frame", {"channel": "green", "shape": shape})
    effective_phase = slm.display(gray)
    interferogram = cam.interferogram(effective_phase)
    carrier, _ = find_carrier(interferogram)
    track = carrier_track(interferogram, carrier)
    pi = PIController()
    correction = pi.update(track["displacement_bins"], track["confidence"])
    bus.publish("optical.measurement", track)

    budget = field_budget(slm.settle_ms, transfer_ms=0.8)
    report = {
        "mode": "SIMULATED — no physical holographic output",
        "version": __version__,
        "tracking": {"confidence": round(pose["confidence"], 3),
                     "position_m": [round(float(v), 4) for v in pose["position_m"]],
                     "anchor_depth_m": round(anchor["depth_m"], 4)},
        "rgb_correlation": {k: round(v["correlation"], 4) for k, v in rgb.items()},
        "rgb_generation_ms_measured": round(gen_ms, 1),
        "size_px": args.size, "gs_iterations": args.iterations,
        "carrier": {"cycles_per_px": [round(float(c), 4) for c in track["carrier_cycles_per_px"]],
                    "visibility": round(track["visibility"], 3),
                    "confidence": round(track["confidence"], 3),
                    "saturation": round(track["saturation"], 4)},
        "pi_correction_bins": [round(float(v), 4) for v in correction],
        "field_budget_180hz": budget,
        "laser": {"emitting": safety.emitting, "note": "never auto-arms"},
        "bus_health": {k: v for k, v in bus.health().items() if v["published"]},
    }
    print(json.dumps(report, indent=2))
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        for name, ch in rgb.items():
            _write_pgm(os.path.join(args.out, f"phase_{name}.pgm"), ch["gray"])
            recon = np.abs(propagate(np.exp(1j * ch["phase"]), pitch,
                                     ch["wavelength_m"], z))
            _write_pgm(os.path.join(args.out, f"recon_{name}.pgm"), recon)
        with open(os.path.join(args.out, "demo_report.json"), "w") as f:
            json.dump(report, f, indent=2)
        print(f"\nWrote phase/reconstruction PGMs + report to {args.out}/")
    return 0


def cmd_hologram(args):
    shape = (args.size, args.size)
    target = demo_target(shape, args.target)
    phase, hist = gerchberg_saxton(target, 8e-6, WAVELENGTHS[args.channel],
                                   args.distance, iterations=args.iterations)
    recon = np.abs(propagate(np.exp(1j * phase), 8e-6,
                             WAVELENGTHS[args.channel], args.distance))
    os.makedirs(args.out, exist_ok=True)
    _write_pgm(os.path.join(args.out, "phase.pgm"), encode_phase(phase))
    _write_pgm(os.path.join(args.out, "reconstruction.pgm"), recon)
    _write_pgm(os.path.join(args.out, "target.pgm"), target)
    print(json.dumps({
        "channel": args.channel, "wavelength_nm": WAVELENGTHS[args.channel] * 1e9,
        "correlation": round(correlation(recon, target), 4),
        "efficiency_in_target": round(diffraction_efficiency(
            phase, 8e-6, WAVELENGTHS[args.channel], args.distance, target > 0.3), 4),
        "gs_history_first_last": [round(hist[0], 4), round(hist[-1], 4)],
        "out": args.out}, indent=2))
    return 0


def cmd_align(_args):
    """Diagnostic alignment mode (text form of VALHOLO --align)."""
    shape = (256, 256)
    cam = SimCamera(shape=shape)
    pi = PIController()
    print("VALHOLO alignment — SIMULATED interferogram")
    print("carrier(cyc/px)      visibility  confidence  saturation  PI correction")
    drift = np.array([0.0, 0.0])
    for step in range(8):
        # simulated thermal drift the loop must absorb
        drift = drift + np.array([0.004, -0.002])
        phase = 2 * np.pi * (drift[0] * np.arange(shape[1])[None, :]
                             + drift[1] * np.arange(shape[0])[:, None])
        img = cam.interferogram(np.broadcast_to(phase, shape).copy())
        carrier, _ = find_carrier(img)
        tr = carrier_track(img, carrier)
        corr = pi.update(tr["displacement_bins"], tr["confidence"])
        print(f"{tr['carrier_cycles_per_px'][0]:+.4f},{tr['carrier_cycles_per_px'][1]:+.4f}   "
              f"{tr['visibility']:.3f}       {tr['confidence']:.3f}       "
              f"{tr['saturation']:.4f}      [{corr[0]:+.4f},{corr[1]:+.4f}]")
    print("Calibration status: simulation backend; physical alignment requires "
          "the bench + interlock (documentation/CALIBRATION.md).")
    return 0


def cmd_benchmark(args):
    """Measured performance — targets are reported next to measurements,
    never substituted for them."""
    results = {}
    for size in (128, 256, 512):
        target = demo_target((size, size), "ring")
        t0 = time.perf_counter()
        phase, _ = gerchberg_saxton(target, 8e-6, 532e-9, 0.15, iterations=10)
        results[f"gs10_{size}px_ms"] = round((time.perf_counter() - t0) * 1e3, 1)
    from .neural import MiniCCNN
    net = MiniCCNN()
    target = demo_target((256, 256), "ring")
    t0 = time.perf_counter()
    for _ in range(5):
        net.forward(target, 8e-6, 532e-9, 0.15)
    results["mini_ccnn_256px_ms_per_frame_cpu"] = round((time.perf_counter() - t0) / 5 * 1e3, 2)
    cam = SimCamera(shape=(256, 256))
    img = cam.interferogram(np.zeros((256, 256)))
    carrier, _ = find_carrier(img)
    t0 = time.perf_counter()
    for _ in range(50):
        carrier_track(img, carrier)
    results["carrier_track_256px_ms"] = round((time.perf_counter() - t0) / 50 * 1e3, 3)
    results["targets_not_claims"] = {
        "neural_inference_ms": 2.2, "heterodyne_track_ms": 0.25,
        "field_hz": 180, "rgb_hz": 60,
        "note": "measure on target phone (ncnn/Vulkan + NEON) before claiming"}
    results["machine"] = f"{os.uname().machine} python {sys.version.split()[0]} numpy {np.__version__}"
    print(json.dumps(results, indent=2))
    return 0


def cmd_serve(args):
    import http.server, functools
    root = os.path.join(os.path.dirname(__file__), "..", "interface", "dashboard")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    print(f"VALHOLO dashboard (simulation) at http://127.0.0.1:{args.port}/  Ctrl-C to stop")
    http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="valholo", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--align", action="store_true", help="diagnostic alignment mode")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("diagnose")
    d = sub.add_parser("demo"); d.add_argument("--size", type=int, default=128)
    d.add_argument("--iterations", type=int, default=25); d.add_argument("--out")
    h = sub.add_parser("hologram")
    h.add_argument("--target", default="ring", choices=["ring", "disc", "bars", "points"])
    h.add_argument("--channel", default="green", choices=list(WAVELENGTHS))
    h.add_argument("--size", type=int, default=256)
    h.add_argument("--distance", type=float, default=0.15)
    h.add_argument("--iterations", type=int, default=40)
    h.add_argument("--out", default="out")
    sub.add_parser("align")
    sub.add_parser("benchmark")
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8765)
    args = p.parse_args(argv)
    if args.align:
        return cmd_align(args)
    fn = {"diagnose": cmd_diagnose, "demo": cmd_demo, "hologram": cmd_hologram,
          "align": cmd_align, "benchmark": cmd_benchmark, "serve": cmd_serve}.get(args.cmd)
    if fn is None:
        p.print_help(); return 2
    return fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
