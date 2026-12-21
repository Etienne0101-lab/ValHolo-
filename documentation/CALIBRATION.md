# Calibration Workflow

1. `valholo diagnose` — capability probe; resolve missing interfaces first.
2. Enclosure closed, interlock verified, eyewear on (SAFETY.md).
3. SLM phase response: display uniform gray ramp, measure phase per level
   interferometrically, fit monotonic LUT (`fit_phase_response`).
4. Carrier calibration: capture reference interferogram, locate carrier
   (`find_carrier`), verify visibility > 0.3 and saturation < 1%.
5. CITL dataset: ~400 commanded-pattern captures (configurable;
   `capture_dataset(n=400)`), split train/validation.
6. Fit BenchProxy (aberration + phase scale + crosstalk); validate on
   held-out captures.
7. Acceptance gate: candidate model promotes only if validation loss
   strictly improves (`ModelStore.promote_if_better`); rollback retained.
8. Per-wavelength profiles for 450/532/638 nm; chromatic registration
   check on a point-grid target.
9. Drift loop: carrier tracking + PI tip/tilt; recalibration triggers on
   drift/temperature/quality thresholds. Never integrate corrections on
   low-confidence measurements.

In simulation the identical pipeline runs against SimSLM/SimCamera:
`run_citl(...)` in `valholo/calibration.py`, covered by tests.
