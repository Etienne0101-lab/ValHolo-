// VALHOLO Android build. Build in GitHub Actions (see
// documentation/ANDROID_DEPLOY.md) — local Gradle daemon loopback is
// unreliable in the Muse sandbox, so CI is the proven path.
plugins {
    id("com.android.application") version "8.5.2" apply false
    id("org.jetbrains.kotlin.android") version "2.0.20" apply false
}
