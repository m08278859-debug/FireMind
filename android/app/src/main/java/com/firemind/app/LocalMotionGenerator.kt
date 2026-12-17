package com.firemind.app

/** Text-to-motion model bridge. Weights and inference stay on this Android device. */
internal object LocalMotionGenerator {
    init {
        System.loadLibrary("stable-diffusion")
        System.loadLibrary("firemind_sd_jni")
    }

    /**
     * Binary response:
     * frameCount, fps, jointCount, bvhByteCount; parents; rest offsets; per-frame
     * joint positions and quaternions; UTF-8 BVH text.
     */
    external fun generate(
        modelPath: String,
        prompt: String,
        seconds: Float,
        seed: Int,
        loop: Boolean,
        threadCount: Int
    ): ByteArray
}
