# VALHOLO Architecture

Phone = compute, spatial intelligence, neural synthesis, calibration.
External assembly = SLM, illumination, optics, deterministic timing
(FPGA/MCU), hardware safety chain. Simulation backends implement the
same interfaces as physical ones and are labelled SIMULATED everywhere.

## Module map (directive structure → shipped code)

| Directive area | Shipped |
|---|---|
| core/runtime_bus, synchronization, memory | `valholo/runtime_bus.py`, C++ `SpscRing` in `core/native/valholo_core.hpp` |
| core/hardware_abstraction, android/device_detection | `valholo/hal.py` capability probe + Android capability report (`MainActivity.kt`) |
| vision/camera_capture, visual_tracking | `SimCamera`, Lucas–Kanade in `valholo/tracking.py`; Camera2 path documented |
| vision/visual_inertial_odometry, pose_estimation | `PoseTracker` fallback; OpenVINS/ORB-SLAM3 behind PoseSource (external, not vendored) |
| holography/wavefront, propagation, phase_reconstruction | `valholo/holography.py` (band-limited ASM, Fresnel, GS) + C++ core |
| holography/neural_cgh | `valholo/neural.py` mini-CCNN |
| holography/rgb_encoding, aberration_correction | `rgb_holograms`, Zernike pre-compensation |
| calibration/citl_training, slm_calibration | `valholo/calibration.py` + acceptance-gated `ModelStore` |
| calibration/interferometry, thermal_compensation | `valholo/interferometry.py` carrier track + PI controller |
| gpu/vulkan, compute_shaders | `gpu/compute_shaders/*.comp` |
| gpu/ncnn | export/integration path below |
| optical_bench/slm_controller, synchronization | `valholo/scheduler.py` field budget + FPGA packet protocol |
| hardware/openscad, bom | `hardware/openscad/holography_kinematic_bench.scad`, `hardware/bom/bom.csv` |
| interface/dashboard, alignment_hud | `interface/dashboard/index.html` (live in-browser GS), `valholo --align` |
| tools/benchmarking, diagnostics | `valholo benchmark`, `valholo diagnose`, `scripts/` |
| tests | `tests/test_valholo.py` (17 tests) + CTest native self-check |

## External references evaluated

CCNN-CGH (complex-valued CNN approach adopted for mini-CCNN), Peng et al.
neural-holography (CITL methodology), holotorch / odak (differentiable
propagation design), ArtifactResilientHolography, slmsuite (SLM
calibration practice), ncnn (on-device Vulkan inference). No external
code is vendored in v1.0.0, so no third-party licence obligations attach;
re-check licences before incorporating any of them.

## ncnn / Vulkan deployment path

1. Train mini-CCNN against BenchProxy/measured captures (CITL).
2. Export weights (`MiniCCNN.weights_dict`) → convert to ncnn param/bin
   with a small converter (complex conv = paired real convs).
3. Run ncnn with Vulkan FP16 where the device reports support; benchmark
   on-device against the 2.2 ms target at the chosen resolution.
4. Phase encode + RGB field selection run as the shipped compute shaders.

## Safety boundary

Autonomous logic may recommend/apply validated software parameters. It
must never modify kernel config, laser safety settings, or hardware
control parameters, and never auto-arm illumination. See SAFETY.md.
