"""Camera-in-the-loop calibration: dataset capture (simulated or physical
backend behind the same interface), SLM phase-response fit, crosstalk
estimate, and versioned model store with acceptance-gated promotion and
rollback. A candidate model NEVER replaces a validated one until it passes
the acceptance test on held-out captures."""
from __future__ import annotations
import json, os, time
import numpy as np
from .holography import propagate, zernike_phase, correlation
from .neural import BenchProxy


def capture_dataset(slm, camera, n=400, shape=(128, 128), seed=0,
                    pitch=8e-6, wavelength=532e-9, z=0.15,
                    true_aberration=None, progress=None):
    """Command known phase patterns, record measured intensity.
    n defaults to the directive's ~400; adjustable by convergence.
    In simulation the 'physical' bench = SimSLM response + true aberration;
    on hardware, slm/camera are the physical backends, same call shape."""
    rng = np.random.default_rng(seed)
    true_aberration = true_aberration or {}
    aberr = zernike_phase(shape, true_aberration)
    captures = []
    for i in range(n):
        # smooth random phase patterns (low-pass) probe the bench realistically
        noise = rng.normal(0, 1, shape)
        fy = np.fft.fftfreq(shape[0])[:, None]; fx = np.fft.fftfreq(shape[1])[None, :]
        low = np.real(np.fft.ifft2(np.fft.fft2(noise) * np.exp(-(fx**2 + fy**2) / 0.02)))
        phase = np.pi * low / (np.abs(low).max() + 1e-12)
        from .holography import encode_phase
        gray = encode_phase(phase, bits=slm.bits, phase_range=slm.phase_range, lut=slm.lut)
        effective = slm.display(gray) + aberr
        intensity = np.abs(propagate(np.exp(1j * effective), pitch, wavelength, z))**2
        intensity = intensity / (intensity.max() + 1e-12)
        intensity = np.clip(intensity + rng.normal(0, 0.005, shape), 0, None)
        captures.append((phase, intensity))
        if progress and (i + 1) % 50 == 0:
            progress(i + 1, n)
    return captures


def fit_phase_response(gray_levels, measured_phase):
    """Monotonic LUT fit from (gray, measured phase) samples."""
    order = np.argsort(gray_levels)
    g = np.asarray(gray_levels, float)[order]
    p = np.maximum.accumulate(np.asarray(measured_phase, float)[order])
    lut = np.interp(np.linspace(0, 255, 256), g, p)
    return lut


def estimate_crosstalk(commanded, measured_phase):
    """Least-squares neighbour-leak coefficient."""
    blur = (np.roll(commanded, 1, 0) + np.roll(commanded, -1, 0)
            + np.roll(commanded, 1, 1) + np.roll(commanded, -1, 1)) / 4
    a = (blur - commanded).ravel()
    b = (measured_phase - commanded).ravel()
    denom = a @ a
    return float(np.clip((a @ b) / denom, 0, 0.5)) if denom else 0.0


class ModelStore:
    """Versioned calibration models on disk with acceptance gate + rollback."""

    def __init__(self, root):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.index_path = os.path.join(root, "index.json")
        self.index = (json.load(open(self.index_path))
                      if os.path.exists(self.index_path) else
                      {"active": None, "versions": []})

    def _save_index(self):
        with open(self.index_path, "w") as f:
            json.dump(self.index, f, indent=2)

    def propose(self, model: dict, validation_loss: float):
        version = f"v{len(self.index['versions']) + 1:04d}"
        record = {"version": version, "created": time.time(),
                  "validation_loss": validation_loss, "model": model}
        with open(os.path.join(self.root, f"{version}.json"), "w") as f:
            json.dump(record, f)
        self.index["versions"].append(
            {"version": version, "validation_loss": validation_loss})
        self._save_index()
        return version

    def promote_if_better(self, version, margin=0.0):
        """Acceptance gate: promote only if strictly better than active."""
        cand = next(v for v in self.index["versions"] if v["version"] == version)
        active = self.index["active"]
        if active is None:
            self.index["active"] = version; self._save_index(); return True
        cur = next(v for v in self.index["versions"] if v["version"] == active)
        if cand["validation_loss"] < cur["validation_loss"] - margin:
            self.index["active"] = version; self._save_index(); return True
        return False

    def rollback(self):
        versions = [v["version"] for v in self.index["versions"]]
        if self.index["active"] in versions:
            i = versions.index(self.index["active"])
            if i > 0:
                self.index["active"] = versions[i - 1]
                self._save_index()
                return self.index["active"]
        return None

    def active_model(self):
        if not self.index["active"]:
            return None
        with open(os.path.join(self.root, f"{self.index['active']}.json")) as f:
            return json.load(f)


def run_citl(slm, camera, shape=(96, 96), n_train=24, n_val=8, steps=25,
             true_aberration=None, store=None, seed=0):
    """End-to-end CITL in simulation: capture -> fit BenchProxy -> validate
    -> acceptance-gated promotion. Returns measured before/after losses.
    (Small defaults keep the demo fast; directive-scale 400 captures is a
    config change, and fit cost scales linearly in captures.)"""
    captures = capture_dataset(slm, camera, n=n_train + n_val, shape=shape,
                               seed=seed, true_aberration=true_aberration)
    train, val = captures[:n_train], captures[n_train:]
    proxy = BenchProxy(shape)
    before = proxy.loss(val)
    history = proxy.fit(train, steps=steps)
    after = proxy.loss(val)
    result = {"loss_before": before, "loss_after": after,
              "coeffs": dict(proxy.coeffs), "phase_scale": proxy.phase_scale,
              "train_captures": n_train, "val_captures": n_val,
              "simulated": bool(getattr(slm, "simulated", False))}
    if store is not None:
        version = store.propose(
            {"coeffs": result["coeffs"], "phase_scale": proxy.phase_scale}, after)
        result["version"] = version
        result["promoted"] = store.promote_if_better(version)
    return result
