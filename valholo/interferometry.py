"""Interferometric drift compensation: heterodyne carrier tracking
(3x3 Fourier stencil around the calibrated carrier), fringe visibility,
saturation detection, PI tip/tilt control with deadband/anti-windup/
rate limiting. The 0.25 ms figure is a benchmark target measured by
`valholo benchmark`, never an assumed result."""
from __future__ import annotations
import numpy as np


def find_carrier(interferogram):
    """Locate the dominant off-axis carrier peak (cycles/pixel)."""
    img = np.asarray(interferogram, float)
    img = img - img.mean()
    spectrum = np.abs(np.fft.fftshift(np.fft.fft2(img * np.hanning(img.shape[1])[None, :]
                                                    * np.hanning(img.shape[0])[:, None])))
    ny, nx = img.shape
    spectrum[ny//2-3:ny//2+4, nx//2-3:nx//2+4] = 0  # kill DC lobe
    py, px = np.unravel_index(np.argmax(spectrum), spectrum.shape)
    return ((px - nx/2) / nx, (py - ny/2) / ny), spectrum


def carrier_track(interferogram, nominal_carrier):
    """3x3 stencil centroid around nominal carrier -> displacement, phase
    drift estimate, visibility, saturation, confidence."""
    img = np.asarray(interferogram, float)
    ny, nx = img.shape
    saturation = float(np.mean((img >= 0.999) | (img <= 0.001)))
    spectrum = np.fft.fftshift(np.fft.fft2(img - img.mean()))
    power = np.abs(spectrum)**2
    cx = int(round(nominal_carrier[0] * nx)) + nx // 2
    cy = int(round(nominal_carrier[1] * ny)) + ny // 2
    stencil = power[cy-1:cy+2, cx-1:cx+2]
    total = stencil.sum()
    if total <= 0:
        return {"ok": False, "confidence": 0.0, "saturation": saturation}
    ys, xs = np.mgrid[-1:2, -1:2]
    dx = float((stencil * xs).sum() / total)
    dy = float((stencil * ys).sum() / total)
    # visibility from carrier power vs DC
    dc = power[ny//2, nx//2]
    visibility = float(min(1.0, 2 * np.sqrt(total / max(dc, 1e-12))))
    phase = float(np.angle(spectrum[cy, cx]))
    confidence = float(np.clip(visibility * (1 - saturation), 0, 1))
    return {
        "ok": confidence > 0.15,
        "carrier_cycles_per_px": ((cx - nx/2 + dx) / nx, (cy - ny/2 + dy) / ny),
        "displacement_bins": (dx, dy),
        "phase_rad": phase,
        "visibility": visibility,
        "saturation": saturation,
        "confidence": confidence,
    }


class PIController:
    """Tip/tilt drift compensation. Refuses to integrate on unreliable
    measurements; deadband + anti-windup + rate limit prevent hunting."""

    def __init__(self, kp=0.4, ki=0.05, deadband=0.02, rate_limit=0.1,
                 integral_limit=1.0, min_confidence=0.15):
        self.kp, self.ki = kp, ki
        self.deadband, self.rate_limit = deadband, rate_limit
        self.integral_limit, self.min_confidence = integral_limit, min_confidence
        self.integral = np.zeros(2)
        self.output = np.zeros(2)
        self.rejected = 0

    def update(self, error_xy, confidence=1.0, dt=1.0):
        err = np.asarray(error_xy, float)
        if confidence < self.min_confidence:
            self.rejected += 1
            return self.output.copy()  # hold; never chase noise
        err = np.where(np.abs(err) < self.deadband, 0.0, err)
        self.integral = np.clip(self.integral + err * dt,
                                -self.integral_limit, self.integral_limit)
        target = -(self.kp * err + self.ki * self.integral)
        step = np.clip(target - self.output, -self.rate_limit, self.rate_limit)
        self.output = self.output + step
        return self.output.copy()

    def stable(self, error_xy, threshold=0.05):
        return bool(np.linalg.norm(error_xy) < threshold)
