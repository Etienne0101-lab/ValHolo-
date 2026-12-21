# Android Deployment

The Android shell (`android/`) reports real on-device capabilities
(Camera2 RAW/manual support, sensor rates, ABI) and is the front door for
the native core. Build it in GitHub Actions: the Muse GitHub App cannot
write workflow files, so add this file yourself once at
`.github/workflows/build-android.yml` in the ValHolo- repo
(GitHub web UI → Add file → Create new file), then run it from Actions.

```yaml
name: Build Android
on: [workflow_dispatch, push]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with: { distribution: temurin, java-version: 17 }
      - name: Install Android SDK command-line tools
        run: |
          mkdir -p $HOME/android-sdk/cmdline-tools
          cd /tmp
          curl -sO https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
          unzip -q commandlinetools-linux-11076708_latest.zip
          mv cmdline-tools $HOME/android-sdk/cmdline-tools/latest
          export ANDROID_HOME=$HOME/android-sdk
          yes | $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager --licenses >/dev/null
          $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager "platforms;android-34" "build-tools;34.0.0"
          echo "ANDROID_HOME=$ANDROID_HOME" >> $GITHUB_ENV
      - name: Build debug APK
        working-directory: android
        run: |
          gradle wrapper --gradle-version 8.7 || true
          ./gradlew assembleDebug || gradle assembleDebug
      - uses: actions/upload-artifact@v4
        with:
          name: valholo-debug-apk
          path: android/app/build/outputs/apk/debug/*.apk
```

Notes: do not root the daily-driver S24 FE for this (Knox). The shell
needs no root. Privileged interfaces, if ever validated, belong in an
isolated root service on a dedicated device.
