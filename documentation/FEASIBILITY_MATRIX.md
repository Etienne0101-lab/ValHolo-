# VALHOLO Engineering Feasibility Matrix

Audit rule: nothing below is claimed working on physical hardware until
measured on that hardware. Classifications: **Now** (implemented + tested
in simulation), **Custom SW**, **Kernel/DT**, **Ext HW**, **Validate**
(experimental validation required), **Redesign**, **Infeasible** (as proposed).

Target device context: Stephen's Samsung Galaxy S24 FE (SM-S721U) is his
daily phone (Knox/SELinux enforcing). Rooting it trips Knox permanently
and is **not recommended**; VALHOLO is designed to run unrooted for
everything except optional privileged interfaces, ideally on a dedicated
device. Chipset/GPU specifics must be confirmed on-device
(`valholo diagnose` + the Android capability report), not assumed.

## Subsystem audit

| Subsystem | Class | Finding |
|---|---|---|
| Classical CGH (band-limited ASM, Fresnel, GS) | **Now** | Implemented, tested; RGB correlation 0.81–0.96 at 128² in demo |
| RGB phase encoding + chromatic pre-scaling | **Now** | Per-wavelength GS + measured-LUT encode; LUT must come from the real SLM |
| Mini-CCNN architecture + training loop | **Now / Validate** | Trainable complex CNN + BenchProxy CITL; no pretrained weights, quality unproven until trained on bench data |
| 2.2 ms neural inference | **Validate** | CPU Python measures ~63 ms @256²; 2.2 ms needs ncnn/Vulkan FP16 on the phone GPU at reduced resolution — plausible for a small model, unproven, never claimed |
| Heterodyne carrier tracking 3×3 stencil | **Now** | Implemented; ~2.7 ms @256² in Python (full FFT dominates), 0.25 ms needs NEON/C++ ROI-DFT — feasible, unmeasured on device |
| PI drift compensation | **Now** | Deadband/anti-windup/rate-limit/confidence gating, tested |
| CITL calibration (~400 captures) | **Now (sim) / Ext HW** | Pipeline + acceptance-gated model store tested in sim; physical captures need bench |
| RuntimeBus | **Now** | Bounded rings + drop counters (Python); lock-free SPSC ring in C++ core |
| IMU pose (fallback) | **Now** | Complementary filter; translation drifts by design — VIO replaces it |
| OpenVINS / ORB-SLAM3 6DoF | **Custom SW / Validate** | External native deps behind PoseSource; not vendored, not yet integrated. Camera2 + SensorManager timestamps are the input path |
| 200–400 Hz IMU | **Validate** | SensorManager fastest rate is device-dependent; many phones cap gyro ~200–500 Hz. Measure, don't assume |
| V4L2 camera access on retail Android | **Infeasible as proposed** | Retail Samsung builds do not expose usable /dev/video* to apps, root or not; camera HAL is proprietary. Use Camera2 (RAW_SENSOR where advertised) |
| Independent dual-camera raw+tracking routing | **Redesign** | MIPI CSI-2 / RDI / media-controller routing is not accessible without vendor kernel/HAL work. Alternative: Camera2 logical multi-camera + RAW stream where supported; otherwise external USB3 camera for measurement |
| Stripping phone camera sensor | **Infeasible / rejected** | Not validated electrically/mechanically; directive itself forbids depending on it |
| DMA-BUF zero-copy camera→GPU | **Custom SW / Validate** | Possible via AHardwareBuffer + Vulkan external memory on some devices; per-device validation |
| USB-C DisplayPort Alt Mode | **Validate** | Must be confirmed on the exact unit (external display/DeX test). Even then, Android compositor owns timing/gamma |
| DRM/KMS master from Android | **Infeasible as proposed** | SurfaceFlinger owns DRM master; retail builds won't hand it to an app, rooted or not, without replacing the display stack |
| Phone as deterministic SLM timing controller | **Redesign** | Android scanout jitter + compositor colour management break phase accuracy. **Adopted fallback: external FPGA/MCU timing controller** (packet protocol implemented + tested); phone remains compute engine |
| 180 Hz field-sequential / 60 Hz RGB | **Ext HW / Validate** | Decided by SLM settle time: 6 ms-settle LCoS ⇒ ~48.7 Hz RGB (computed, demo-verified). True 180 Hz needs a fast SLM (ferroelectric/DMD-class phase devices differ) + FPGA sync |
| Laser sync | **Ext HW** | FPGA/MCU triggers; hardware interlock + shutter mandatory |
| Vulkan compute | **Custom SW** | Shaders shipped (phase encode, RGB field); host integration + per-device FP16 validation remain |
| ncnn inference | **Custom SW** | Export path documented; integration + on-device benchmark remain |
| OpenXR/Monado | **Validate** | Monado on retail Android is experimental; spatial interface kept engine-agnostic |
| Optomechanics 60 mm axis | **Validate** | Parametric OpenSCAD shipped; fit depends on chosen SLM/lenses. PETG-CF alone won't hold sub-micron alignment — commercial kinematic mounts required |
| Autonomous startup/calibration triggers | **Now (logic) / Ext HW** | Detection, diagnostics, model versioning/rollback implemented; physical triggers need bench sensors |
| Laser safety | **Ext HW** | Software interlock model implemented + tested; it never substitutes for hardware interlock, enclosure, eyewear, safety review |

## Highest-priority architectural corrections (adopted)

1. **External timing controller is the primary display path**, not a
   fallback: Android cannot give deterministic, gamma-clean scanout.
2. **Camera2 / external USB camera replaces V4L2 sensor routing.**
3. **No root requirement** for the core platform; privileged access, if
   ever needed, is isolated and optional. Do not root the daily S24 FE.
4. **Rates follow measured SLM settle time**; the scheduler reduces rate
   rather than sacrificing phase accuracy.
5. **Simulation is a first-class backend** behind the same interfaces,
   labelled everywhere; physical claims wait for bench measurements.

## Performance budgets (measured here, x86_64, Python/NumPy)

`valholo benchmark`: GS-10 128² ≈ 58 ms, 256² ≈ 355 ms, 512² ≈ 1.5 s;
mini-CCNN 256² ≈ 63 ms CPU; carrier track 256² ≈ 2.7 ms. Native C++
GS-30 @128² ≈ 0.85 s single-threaded naive FFT. These are baselines to
beat with Vulkan/ncnn/NEON on-device — the directive's targets
(2.2 ms / 0.25 ms / 180 Hz) remain targets until measured there.
Full-HD phase frames are 2 MB/field (8-bit), 360 MB/s at 180 Hz raw —
another reason the FPGA controller buffers fields locally and the phone
streams at RGB rate or below.
