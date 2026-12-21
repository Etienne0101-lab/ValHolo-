# Models

No pretrained weights ship with VALHOLO v1.0.0 — claiming otherwise would
be fabrication. Mini-CCNN weights are produced by CITL training against
your bench (`valholo/calibration.py`), versioned through `ModelStore`
with acceptance-gated promotion and rollback, and exported for ncnn
inference per `documentation/ARCHITECTURE.md`. Calibration models are
hardware-specific: a model fitted on one bench is not valid on another.
