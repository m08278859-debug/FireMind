package com.firemind.app

/** Local JNI bridge. Inference uses only files stored on this Android device. */
internal object LocalImageGenerator {
    init {
        System.loadLibrary("stable-diffusion")
        System.loadLibrary("firemind_sd_jni")
    }

    external fun createContext(
        modelPath: String,
        taesdPath: String,
        threadCount: Int
    ): Long

    /** Returns width, height (native-endian Int32) followed by RGBA pixels. */
    external fun generateImage(
        handle: Long,
        prompt: String,
        width: Int,
        height: Int,
        steps: Int,
        guidance: Float,
        seed: Long
    ): ByteArray

    external fun destroyContext(handle: Long)
}
