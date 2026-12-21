#!/bin/sh
# VALHOLO install (simulation + compute core). No root, no laser, no risk.
set -e
python3 -m pip install -r requirements.txt
python3 -m valholo.cli diagnose
