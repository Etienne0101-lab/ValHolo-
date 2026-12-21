"""Neural CGH: mini-CCNN (complex-valued CNN) + differentiable BenchProxy.

Honesty contract: this ships the architecture, a trainable implementation,
and a camera-in-the-loop training loop that fits weights to a measured (or
simulated) bench. It does NOT ship pretrained weights and makes no claim
of 2.2 ms inference — latency is whatever `valholo benchmark` measures on
the target. Reference architectures evaluated (licence/maintenance notes in
documentation/ARCHITECTURE.md): CCNN-CGH, neural-holography (Peng et al.),
holotorch, ArtifactResilientHolography, odak, slmsuite, ncnn for on-device
Vulkan inference of the exported model.
"""
from __future__ import annotations
import numpy as np
from .holography import propagate, wrap_phase, correlation


def complex_conv2d(x, w_real, w_imag):
    """Complex convolution via real/imag decomposition (FFT-based)."""
    def conv(a, k):
        kh, kw = k.shape
        padded = np.zeros_like(a)
        padded[:kh, :kw] = k
        padded = np.roll(padded, (-kh//2, -kw//2), axis=(0, 1))
        return np.real(np.fft.ifft2(np.fft.fft2(a) * np.fft.fft2(padded)))
    xr, xi = np.real(x), np.imag(x)
    return (conv(xr, w_real) - conv(xi, w_imag)) + 1j * (conv(xr, w_imag) + conv(xi, w_real))


class MiniCCNN:
    """2-layer complex CNN: target field -> phase. Weights are small,
    serialisable, and trainable against BenchProxy / measured captures."""

    def __init__(self, kernel=5, seed=0):
        rng = np.random.default_rng(seed)
        scale = 0.1
        self.w1r = rng.normal(0, scale, (kernel, kernel))
        self.w1i = rng.normal(0, scale, (kernel, kernel))
        self.w2r = rng.normal(0, scale, (kernel, kernel))
        self.w2i = rng.normal(0, scale, (kernel, kernel))
        self.trained_steps = 0

    def forward(self, target_amp, pitch, wavelength, z):
        # back-propagate target to SLM plane as network input field
        field = propagate(np.asarray(target_amp, float).astype(complex),
                          pitch, wavelength, -z)
        field = field / (np.abs(field).max() + 1e-12)
        h = complex_conv2d(field, self.w1r, self.w1i)
        h = np.tanh(np.real(h)) + 1j * np.tanh(np.imag(h))  # complex tanh split
        out = complex_conv2d(h, self.w2r, self.w2i)
        # residual: network corrects the classical back-propagation phase
        return wrap_phase(np.angle(field) + 0.5 * np.angle(out + 1e-9))

    def reconstruct(self, target_amp, pitch, wavelength, z):
        phase = self.forward(target_amp, pitch, wavelength, z)
        recon = np.abs(propagate(np.exp(1j * phase), pitch, wavelength, z))
        return phase, correlation(recon, target_amp)

    def weights_dict(self):
        return {k: getattr(self, k).tolist() for k in ("w1r", "w1i", "w2r", "w2i")}

    def load_weights(self, d):
        for k in ("w1r", "w1i", "w2r", "w2i"):
            setattr(self, k, np.asarray(d[k], float))


class BenchProxy:
    """Differentiable-ish optical proxy: Zernike aberration + SLM phase
    scale + crosstalk. Fitted to captures by gradient descent on the
    aberration coefficients (finite-difference gradients; the parameter
    count is small by design)."""

    TERMS = ("tip", "tilt", "defocus", "astig_x", "astig_y", "coma_x", "spherical")

    def __init__(self, shape, pitch=8e-6, wavelength=532e-9, z=0.15):
        self.shape, self.pitch, self.wavelength, self.z = shape, pitch, wavelength, z
        self.coeffs = {t: 0.0 for t in self.TERMS}
        self.phase_scale = 1.0
        self.crosstalk = 0.0

    def predict_intensity(self, phase):
        from .holography import zernike_phase
        aberr = zernike_phase(self.shape, self.coeffs)
        effective = self.phase_scale * np.asarray(phase) + aberr
        if self.crosstalk:
            blur = (np.roll(effective, 1, 0) + np.roll(effective, -1, 0)
                    + np.roll(effective, 1, 1) + np.roll(effective, -1, 1)) / 4
            effective = (1 - self.crosstalk) * effective + self.crosstalk * blur
        return np.abs(propagate(np.exp(1j * effective), self.pitch,
                                self.wavelength, self.z))**2

    def loss(self, captures):
        """captures: list of (commanded_phase, measured_intensity)."""
        total = 0.0
        for phase, measured in captures:
            pred = self.predict_intensity(phase)
            pred = pred / (pred.max() + 1e-12)
            meas = measured / (measured.max() + 1e-12)
            total += float(np.mean((pred - meas)**2))
        return total / max(len(captures), 1)

    def fit(self, captures, steps=60, lr=0.3, eps=1e-3):
        """Coordinate gradient descent; returns loss history."""
        history = [self.loss(captures)]
        params = list(self.TERMS) + ["phase_scale"]
        for _ in range(steps):
            for name in params:
                orig = self.coeffs[name] if name in self.coeffs else self.phase_scale
                def setv(v):
                    if name in self.coeffs:
                        self.coeffs[name] = v
                    else:
                        self.phase_scale = v
                setv(orig + eps); lp = self.loss(captures)
                setv(orig - eps); lm = self.loss(captures)
                grad = (lp - lm) / (2 * eps)
                setv(orig - lr * np.clip(grad, -2, 2) * 0.05)
            history.append(self.loss(captures))
        return history
