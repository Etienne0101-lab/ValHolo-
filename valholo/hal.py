"""Hardware abstraction: capability detection + simulation backends.

Rule enforced throughout VALHOLO: a capability is only reported present
when a probe actually found it. Root access alone never implies V4L2 raw
camera routing, DRM master, or DisplayPort Alt Mode (see
documentation/FEASIBILITY_MATRIX.md). Simulated devices are labelled
SIMULATED in every report and can never be mistaken for physical output.
"""
from __future__ import annotations
import glob, os, platform, shutil, subprocess
import numpy as np


def detect_capabilities():
    """Probe this machine. Returns dict capability -> {present, evidence}."""
    caps = {}
    def put(name, present, evidence):
        caps[name] = {"present": bool(present), "evidence": evidence}

    put("arm64", platform.machine() in ("aarch64", "arm64"), platform.machine())
    put("linux", platform.system() == "Linux", platform.platform())
    put("android", os.path.exists("/system/build.prop")
        or "ANDROID_ROOT" in os.environ, "build.prop / ANDROID_ROOT")
    put("root", hasattr(os, "geteuid") and os.geteuid() == 0,
        f"euid={os.geteuid() if hasattr(os,'geteuid') else 'n/a'}")
    videos = sorted(glob.glob("/dev/video*"))
    put("v4l2_devices", videos, ", ".join(videos) or "no /dev/video* nodes")
    iio = sorted(glob.glob("/sys/bus/iio/devices/iio:device*"))
    put("iio_sensors", iio, ", ".join(iio) or "no IIO devices in sysfs")
    dri = sorted(glob.glob("/dev/dri/card*"))
    put("drm_devices", dri, ", ".join(dri) or "no /dev/dri/card* nodes")
    vk = shutil.which("vulkaninfo")
    put("vulkaninfo", vk, vk or "vulkaninfo not installed (GPU unknown, not absent)")
    try:
        import numpy  # noqa
        put("numpy", True, numpy.__version__)
    except Exception as e:  # pragma: no cover
        put("numpy", False, str(e))
    put("displayport_alt_mode", False,
        "cannot be probed from userspace; verify on-device (DeX/external display)")
    put("raw_bayer_camera", False,
        "requires per-device Camera2 RAW_SENSOR / V4L2 RDI validation")
    put("slm_attached", False, "no SLM driver bound; simulation backend active")
    return caps


class LaserSafety:
    """Independent interlock model. Illumination can NEVER auto-activate:
    containment + interlock + explicit operator arm are all required, and
    any fault drops to shutter-closed. Mirrors the required hardware
    interlock; software alone is not a safety device (documentation/SAFETY.md)."""

    def __init__(self):
        self.containment_closed = False
        self.interlock_ok = False
        self.operator_armed = False
        self.shutter_open = False
        self.faults = []

    def arm(self, operator_confirmed: bool):
        if not operator_confirmed:
            self.faults.append("arm refused: no operator confirmation")
            return False
        if not (self.containment_closed and self.interlock_ok):
            self.faults.append("arm refused: containment/interlock unknown or open")
            return False
        self.operator_armed = True
        return True

    def open_shutter(self):
        if self.operator_armed and self.containment_closed and self.interlock_ok:
            self.shutter_open = True
            return True
        self.faults.append("shutter refused: not armed/contained")
        return False

    def emergency_stop(self, reason="operator"):
        self.shutter_open = False
        self.operator_armed = False
        self.faults.append(f"emergency stop: {reason}")

    @property
    def emitting(self):
        return self.shutter_open and self.operator_armed


class SimSLM:
    """Phase-only LCoS simulation: finite phase range, gray->phase LUT,
    pixel crosstalk blur, settling time. Labelled SIMULATED."""
    simulated = True

    def __init__(self, shape=(256, 256), pitch=8e-6, bits=8,
                 phase_range=1.9 * np.pi, crosstalk=0.08, settle_ms=6.0):
        self.shape, self.pitch, self.bits = shape, pitch, bits
        self.phase_range, self.crosstalk, self.settle_ms = phase_range, crosstalk, settle_ms
        g = np.linspace(0, 1, 2**bits)
        self.lut = phase_range * (g ** 1.15)  # nonlinear device response

    def display(self, gray):
        from .holography import decode_phase
        phase = decode_phase(gray, self.bits, self.phase_range, lut=self.lut)
        if self.crosstalk:
            k = self.crosstalk / 4
            blurred = (np.roll(phase, 1, 0) + np.roll(phase, -1, 0)
                       + np.roll(phase, 1, 1) + np.roll(phase, -1, 1))
            phase = (1 - self.crosstalk) * phase + k * blurred
        return phase


class SimCamera:
    """Measurement camera simulation: interferogram + noise + saturation."""
    simulated = True

    def __init__(self, shape=(256, 256), seed=0):
        self.shape = shape
        self.rng = np.random.default_rng(seed)

    def interferogram(self, phase, carrier=(0.18, 0.05), visibility=0.85,
                      noise=0.02, exposure=1.0):
        ny, nx = self.shape
        y, x = np.mgrid[0:ny, 0:nx]
        fringe = 0.5 * (1 + visibility * np.cos(
            2 * np.pi * (carrier[0] * x + carrier[1] * y) + phase))
        img = exposure * fringe + self.rng.normal(0, noise, self.shape)
        return np.clip(img, 0, 1)

    def tracking_frame(self, t=0.0):
        ny, nx = self.shape
        y, x = np.mgrid[0:ny, 0:nx]
        img = 0.5 + 0.3 * np.sin((x + 20 * np.sin(t)) / 9) * np.cos((y + 15 * np.cos(t)) / 11)
        return np.clip(img + self.rng.normal(0, 0.01, self.shape), 0, 1)


class SimIMU:
    simulated = True

    def __init__(self, rate_hz=200, seed=0):
        self.rate_hz = rate_hz
        self.rng = np.random.default_rng(seed)
        self.bias_g = np.array([0.001, -0.002, 0.0005])
        self.bias_a = np.array([0.02, -0.01, 0.03])

    def sample(self, t):
        gyro = np.array([0.1 * np.sin(0.7 * t), 0.08 * np.cos(0.5 * t),
                         0.05 * np.sin(0.3 * t)]) + self.bias_g \
            + self.rng.normal(0, 0.0005, 3)
        accel = np.array([0.2 * np.sin(0.4 * t), 0.1 * np.cos(0.6 * t), 9.81]) \
            + self.bias_a + self.rng.normal(0, 0.01, 3)
        return {"t": t, "gyro_rad_s": gyro, "accel_m_s2": accel,
                "temp_c": 34.0 + 0.5 * np.sin(t / 60)}
