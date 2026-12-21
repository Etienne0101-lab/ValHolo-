#!/bin/sh
# Dashboard deploys via GitHub Pages from docs/ (Settings -> Pages -> main /docs).
# Android APK builds in GitHub Actions; see documentation/ANDROID_DEPLOY.md.
set -e
cp interface/dashboard/index.html docs/index.html
echo "docs/index.html refreshed. Push, then enable Pages: main branch, /docs folder."
