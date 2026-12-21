# VALHOLO

**Autonomous Mobile Computational Holography, Optical Intelligence &
Spatial Projection Platform** — a rooted-phone-class compute engine for
AR computer-generated holography: neural + classical wavefront synthesis,
spatial tracking, interferometric drift compensation, camera-in-the-loop
calibration, and synchronized RGB phase-only SLM reconstruction.

> **Status, honestly:** v1.0.0 is a fully functional *simulation-mode*
> holographic generation engine plus the complete software architecture
> for the physical platform. Every subsystem runs end-to-end against
> labelled simulation backends through the same interfaces physical
> hardware will use. No physical holographic output is claimed: that
> requires the optical bench (BOM + OpenSCAD included), a measured SLM,
> the external timing controller, and the safety chain. The engineering
> audit in [`documentation/FEASIBILITY_MATRIX.md`](documentation/FEASIBILITY_MATRIX.md)
> classifies every directive subsystem — including the parts of the
> original design that are infeasible on retail Android (V4L2 sensor
> routing, DRM master, phone-as-timing-controller) and the adopted
> corrections.

## Quick start

```sh
pip install -r requirements.txt
python3 -m valholo.cli diagnose     # capability probe of this machine
python3 -m valholo.cli demo --out out   # closed-loop simulated run + PGMs
python3 -m valholo.cli hologram --target ring --channel green
python3 -m valholo.cli --align      # interferometric alignment diagnostics
python3 -m valholo.cli benchmark    # measured performance vs targets
python3 -m valholo.cli serve        # dashboard at http://127.0.0.1:8765
python3 -m unittest discover -s tests   # 17 tests
./scripts/build.sh                  # native C++20 core + self-check
```

The dashboard (`interface/dashboard/index.html`, also `docs/` for GitHub
Pages) computes real Gerchberg–Saxton holograms live in the browser.

## What's implemented and verified

- **Classical CGH reference engine** — band-limited angular spectrum,
  Fresnel, Gerchberg–Saxton, Zernike aberration pre-compensation,
  measured-LUT phase encoding. Demo RGB correlation 0.81–0.96.
- **Neural CGH** — trainable mini-CCNN (complex-valued CNN) + differentiable
  BenchProxy; CITL training fits the bench, acceptance-gated model store
  with rollback. No pretrained weights are claimed.
- **Closed loop** — simulated SLM (nonlinear LUT, crosstalk, settle time),
  interferogram capture, heterodyne carrier tracking (3×3 stencil),
  PI drift compensation with confidence gating.
- **Spatial** — IMU complementary-filter pose, prediction, world→optical
  anchoring with calibrated extrinsic, Lucas–Kanade tracking; OpenVINS /
  ORB-SLAM3 are the designated on-device VIO engines behind the same
  interface (external, not vendored).
- **RGB field-sequential** — per-wavelength (450/532/638 nm) encoding with
  chromatic pre-scaling; scheduler computes achievable rate from measured
  SLM settle time (6 ms LCoS ⇒ ~48.7 Hz RGB, not a pretend 180 Hz) and
  speaks a CRC-checked packet protocol to the external FPGA/MCU timing
  controller — the adopted correction for Android's non-deterministic scanout.
- **Safety** — laser interlock model that can never auto-arm (tested);
  hardware interlock/enclosure/eyewear requirements in
  [`documentation/SAFETY.md`](documentation/SAFETY.md).
- **Native core** — C++20 lock-free SPSC ring, FFT, ASM, GS (self-check
  correlation 0.98 @128²); Vulkan compute shaders for phase encode and
  RGB field selection; Android capability-report shell (Camera2 RAW,
  sensor rates) built via GitHub Actions.
- **Optomechanics** — parametric OpenSCAD kinematic bench (60 mm axis
  target) + BOM. Printed parts locate commercial kinematic mounts; they
  do not replace them.

## Milestones

1. Core platform, HAL, RuntimeBus, diagnostics — **done (sim)**
2. Sensor + spatial tracking — **fallback done; OpenVINS integration open**
3. Computational holography (classical + neural) — **done (sim)**
4. External SLM integration — **protocol + scheduler done; hardware open**
5. Optical measurement + CITL calibration — **done (sim); bench open**
6. Full-color field-sequential — **encoding done; rate awaits fast SLM + FPGA**
7. Autonomous operation — **logic done; physical triggers open**

## Layout

`valholo/` Python engine · `core/native/` C++20 · `android/` Kotlin shell ·
`gpu/compute_shaders/` Vulkan GLSL · `hardware/` OpenSCAD + BOM ·
`interface/dashboard/` web console · `documentation/` audit, architecture,
calibration, safety, deployment · `tests/` · `scripts/` · `config/`

MIT licence. Laser hardware is hazardous: read `documentation/SAFETY.md`
before building anything optical.
