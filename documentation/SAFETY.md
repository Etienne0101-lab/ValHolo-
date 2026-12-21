# Optical Safety — read before building the bench

RGB laser illumination for holography is typically Class 3B or Class 4:
direct and specularly reflected beams can cause permanent eye injury
faster than the blink reflex, at all three VALHOLO wavelengths.

Non-negotiable requirements before operating physical illumination:

- Fully enclosed, interlocked beam path; opening the enclosure closes a
  **hardware** shutter independent of software.
- Key-switch / deliberate operator arm; VALHOLO software never auto-arms
  (enforced and tested in `valholo/hal.py::LaserSafety`).
- Wavelength- and power-rated eyewear for everyone in the room.
- Beam blocks/dumps for every unused diffraction order and reflection.
- Emergency stop that cuts laser drive power, not just a software flag.
- Independent optical safety review by a qualified person before first
  power-up, and compliance with local laser regulations (e.g. ANSI Z136,
  FDA/CDRH in the US).

Software interlocks in this repository model the logic; they are not a
safety device and never substitute for the hardware chain above.
