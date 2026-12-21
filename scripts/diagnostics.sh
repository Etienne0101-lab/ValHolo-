#!/bin/sh
set -e
python3 -m valholo.cli diagnose
python3 -m valholo.cli --align
