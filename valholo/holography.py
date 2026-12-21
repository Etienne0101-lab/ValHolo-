"""Classical computational holography: band-limited ASM, Fresnel, Gerchberg-Saxton,
phase encoding, Zernike aberrations, RGB chromatic handling, metrics.

All propagation is scalar diffraction. Units: metres unless stated.
This module is the reference backend: VALHOLO generates valid phase-only
holograms with no trained weights and no physical hardware.
"""
from __future__ import annotations
import numpy as np

WAVELENGTHS = {"blue": 450e-9, "green": 532e-9, "red": 638e-9}


def _freq_grids(shape, pitch):
    ny, nx = shape
    fx = np.fft.fftfreq(nx, d=pitch)
    fy = np.fft.fftfreq(ny, d=pitch)
    return np.meshgrid(fx, fy)


def asm_transfer(shape, pitch, wavelength, z, band_limit=True):
    """Angular-spectrum transfer function H(fx,fy) for distance z.

    Band limiting (Matsushima) suppresses aliasing at large z / wide angles.
    Evanescent components (|f| > 1/lambda) are zeroed, never amplified.
    """
    fx, fy = _freq_grids(shape, pitch)
    f2 = fx**2 + fy**2
    inv_l2 = 1.0 / wavelength**2
    propagating = f2 < inv_l2
    kz = np.zeros_like(f2)
    kz[propagating] = np.sqrt(inv_l2 - f2[propagating])
    H = np.zeros(shape, dtype=complex)
    H[propagating] = np.exp(2j * np.pi * z * kz[propagating])
    if band_limit and z != 0:
        # Matsushima band limit per axis
        ny, nx = shape
        for axis, (n, f) in enumerate(((nx, fx), (ny, fy))):
            limit = 1.0 / (wavelength * np.sqrt((2 * abs(z) / (n * pitch))**2 + 1))
            H[np.abs(f) > limit] = 0
    return H


def propagate(field, pitch, wavelength, z, method="asm"):
    """Propagate a complex field by z (negative z = back-propagation)."""
    field = np.asarray(field, dtype=complex)
    if method == "asm":
        H = asm_transfer(field.shape, pitch, wavelength, z)
        return np.fft.ifft2(np.fft.fft2(field) * H)
    if method == "fresnel":
        ny, nx = field.shape
        x = (np.arange(nx) - nx / 2) * pitch
        y = (np.arange(ny) - ny / 2) * pitch
        xx, yy = np.meshgrid(x, y)
        k = 2 * np.pi / wavelength
        chirp = np.exp(1j * k / (2 * z) * (xx**2 + yy**2))
        out = np.fft.fftshift(np.fft.fft2(np.fft.ifftshift(field * chirp)))
        return out * np.exp(1j * k * z) / (1j * wavelength * z)
    raise ValueError(f"unknown method {method!r}")


def gerchberg_saxton(target_amp, pitch, wavelength, z, iterations=30, seed=0,
                    aberration_phase=None, init_phase=None):
    """Phase-only hologram for target amplitude at distance z.

    Returns (phase in [-pi,pi], history of reconstruction correlation).
    Aberration phase (radians, SLM plane) is pre-compensated by subtraction.
    """
    rng = np.random.default_rng(seed)
    target_amp = np.asarray(target_amp, dtype=float)
    target_amp = target_amp / (target_amp.max() + 1e-12)
    phase = (rng.uniform(-np.pi, np.pi, target_amp.shape)
             if init_phase is None else np.array(init_phase, dtype=float))
    history = []
    for _ in range(iterations):
        slm = np.exp(1j * phase)
        image = propagate(slm, pitch, wavelength, z)
        history.append(correlation(np.abs(image), target_amp))
        constrained = target_amp * np.exp(1j * np.angle(image))
        back = propagate(constrained, pitch, wavelength, -z)
        phase = np.angle(back)
    if aberration_phase is not None:
        phase = wrap_phase(phase - np.asarray(aberration_phase))
    return phase, history


def wrap_phase(phase):
    return (np.asarray(phase) + np.pi) % (2 * np.pi) - np.pi


def encode_phase(phase, bits=8, phase_range=2 * np.pi, gamma=1.0,
                 lut=None):
    """Encode phase to SLM gray levels. `lut` (measured gray->phase) inverts
    the real device response; without it, ideal linear response is assumed
    and that assumption must be labelled as such (see calibration module)."""
    # phase is modulo 2pi; a device with phase_range < 2pi cannot reach the
    # top of the circle, so desired phase clips at the device maximum
    desired = np.minimum(np.asarray(phase, dtype=float) % (2 * np.pi), phase_range)
    if lut is not None:
        lut = np.asarray(lut, dtype=float)
        gray_axis = np.linspace(0, 1, len(lut))
        frac = np.interp(desired, lut, gray_axis)
    else:
        frac = (desired / phase_range) ** (1.0 / gamma)
    levels = 2**bits - 1
    return np.round(frac * levels).astype(np.uint16 if bits > 8 else np.uint8)


def decode_phase(gray, bits=8, phase_range=2 * np.pi, lut=None):
    levels = 2**bits - 1
    frac = np.asarray(gray, dtype=float) / levels
    if lut is not None:
        return np.interp(frac, np.linspace(0, 1, len(lut)), np.asarray(lut))
    return frac * phase_range


def zernike_phase(shape, coeffs):
    """Aberration phase (radians) from low-order Zernike-like terms.
    coeffs keys: piston, tip, tilt, defocus, astig_x, astig_y, coma_x,
    coma_y, spherical. Coefficients are radians RMS-ish amplitudes."""
    ny, nx = shape
    x = np.linspace(-1, 1, nx)
    y = np.linspace(-1, 1, ny)
    xx, yy = np.meshgrid(x, y)
    r2 = xx**2 + yy**2
    terms = {
        "piston": np.ones_like(xx), "tip": xx, "tilt": yy,
        "defocus": 2 * r2 - 1, "astig_x": xx**2 - yy**2,
        "astig_y": 2 * xx * yy, "coma_x": (3 * r2 - 2) * xx,
        "coma_y": (3 * r2 - 2) * yy, "spherical": 6 * r2**2 - 6 * r2 + 1,
    }
    out = np.zeros(shape)
    for name, c in coeffs.items():
        if name not in terms:
            raise ValueError(f"unknown aberration term {name!r}")
        out = out + c * terms[name]
    return out


def chromatic_scale(wavelength, reference=532e-9):
    """Reconstruction scales ~lambda; pre-scale target by ref/lambda so all
    three channels register at the same physical size."""
    return reference / wavelength


def rgb_holograms(target_rgb, pitch, z, iterations=25, seed=0,
                  aberrations=None, slm_bits=8):
    """target_rgb: HxWx3 amplitude in [0,1] (R,G,B order).
    Returns dict channel -> {phase, gray, correlation, wavelength}."""
    aberrations = aberrations or {}
    out = {}
    for idx, name in enumerate(("red", "green", "blue")):
        lam = WAVELENGTHS[name]
        target = np.asarray(target_rgb[:, :, idx], dtype=float)
        # chromatic pre-scaling via Fourier-domain resampling approximation:
        # scale factor applied as target zoom through interpolation
        s = chromatic_scale(lam)
        if abs(s - 1.0) > 1e-3:
            target = _zoom_center(target, s)
        phase, hist = gerchberg_saxton(
            target, pitch, lam, z, iterations=iterations, seed=seed + idx,
            aberration_phase=aberrations.get(name))
        recon = np.abs(propagate(np.exp(1j * phase), pitch, lam, z))
        out[name] = {
            "phase": phase, "gray": encode_phase(phase, bits=slm_bits),
            "wavelength_m": lam, "correlation": correlation(recon, target),
            "history": hist,
        }
    return out


def _zoom_center(img, scale):
    ny, nx = img.shape
    y = (np.arange(ny) - ny / 2) / scale + ny / 2
    x = (np.arange(nx) - nx / 2) / scale + nx / 2
    xi = np.clip(np.round(x).astype(int), 0, nx - 1)
    yi = np.clip(np.round(y).astype(int), 0, ny - 1)
    return img[np.ix_(yi, xi)]


def correlation(a, b):
    a = np.asarray(a, dtype=float).ravel()
    b = np.asarray(b, dtype=float).ravel()
    a, b = a - a.mean(), b - b.mean()
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(a @ b / denom) if denom else 0.0


def psnr(a, b, peak=1.0):
    mse = float(np.mean((np.asarray(a, float) - np.asarray(b, float))**2))
    return float("inf") if mse == 0 else 10 * np.log10(peak**2 / mse)


def diffraction_efficiency(phase, pitch, wavelength, z, target_mask):
    """Fraction of reconstructed energy inside target_mask (bool array)."""
    recon = np.abs(propagate(np.exp(1j * phase), pitch, wavelength, z))**2
    total = recon.sum()
    return float(recon[np.asarray(target_mask, bool)].sum() / total) if total else 0.0


def demo_target(shape=(128, 128), kind="ring"):
    """Deterministic synthetic targets for simulation/benchmarks."""
    ny, nx = shape
    y, x = np.mgrid[0:ny, 0:nx]
    cx, cy = nx / 2, ny / 2
    r = np.hypot(x - cx, y - cy)
    if kind == "ring":
        return np.exp(-((r - min(nx, ny) * 0.28)**2) / (2 * 3.0**2))
    if kind == "disc":
        return (r < min(nx, ny) * 0.3).astype(float)
    if kind == "bars":
        return ((x // 8) % 2).astype(float) * (r < min(nx, ny) * 0.45)
    if kind == "points":
        out = np.zeros(shape)
        for dy, dx in ((-20, -20), (-20, 20), (20, 0), (0, 0)):
            out[int(cy + dy), int(cx + dx)] = 1.0
        return out
    raise ValueError(kind)
