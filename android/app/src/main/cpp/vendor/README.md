# Native runtime source

The Android Gradle build expects the pinned stable-diffusion.cpp source and its ggml submodule in:

vendor/stable-diffusion.cpp/

The GitHub Actions workflow fetches the exact upstream commit and initializes the required ggml submodule. The source tree is not vendored into the FireMind repository. The native CPU runtime is compiled for arm64-v8a and exposed to Kotlin through firemind_sd_jni.cpp.
