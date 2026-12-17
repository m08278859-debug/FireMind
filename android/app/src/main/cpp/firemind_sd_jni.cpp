#include <jni.h>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <limits>
#include <mutex>
#include <new>
#include <string>
#include <vector>
#include "stable-diffusion.h"

namespace {
struct Engine {
    sd_ctx_t* context = nullptr;
    std::mutex mutex;
};

void fail(JNIEnv* env, const std::string& message) {
    jclass cls = env->FindClass("java/lang/IllegalStateException");
    if (cls) {
        env->ThrowNew(cls, message.c_str());
        env->DeleteLocalRef(cls);
    }
}

std::string utf8(JNIEnv* env, jstring value) {
    if (!value) return {};
    const char* chars = env->GetStringUTFChars(value, nullptr);
    if (!chars) return {};
    std::string result(chars);
    env->ReleaseStringUTFChars(value, chars);
    return result;
}

std::string last_error(const char* fallback) {
    const char* error = sd_get_last_error();
    return error && *error ? error : fallback;
}
}

extern "C" JNIEXPORT jlong JNICALL
Java_com_firemind_app_LocalImageGenerator_createContext(
    JNIEnv* env, jobject, jstring modelPathValue, jstring taesdPathValue, jint threadsValue) {
    const std::string modelPath = utf8(env, modelPathValue);
    const std::string taesdPath = utf8(env, taesdPathValue);
    if (modelPath.empty() || taesdPath.empty()) {
        fail(env, "Не найдены файлы DreamShaper или TAESD.");
        return 0;
    }

    sd_ctx_opt_t* options = sd_ctx_opt_create();
    if (!options) {
        fail(env, "Не удалось создать настройки локальной модели.");
        return 0;
    }

    const int threads = std::clamp(static_cast<int>(threadsValue), 1, 4);
    const bool ok =
        sd_opt_set_string(options, "model_path", modelPath.c_str()) == SD_STATUS_OK &&
        sd_opt_set_string(options, "taesd_path", taesdPath.c_str()) == SD_STATUS_OK &&
        sd_opt_set_int(options, "n_threads", threads) == SD_STATUS_OK &&
        sd_opt_set_bool(options, "enable_mmap", true) == SD_STATUS_OK;

    if (!ok) {
        const std::string error = last_error("Неподдерживаемые параметры модели.");
        sd_opt_free(options);
        fail(env, error);
        return 0;
    }

    Engine* engine = new (std::nothrow) Engine();
    if (!engine) {
        sd_opt_free(options);
        fail(env, "Недостаточно памяти для создания движка.");
        return 0;
    }

    const sd_status_t status = sd_ctx_create(options, &engine->context);
    sd_opt_free(options);
    if (status != SD_STATUS_OK || !engine->context) {
        const std::string error = last_error("Не удалось загрузить модель.");
        delete engine;
        fail(env, error);
        return 0;
    }
    return reinterpret_cast<jlong>(engine);
}

extern "C" JNIEXPORT jbyteArray JNICALL
Java_com_firemind_app_LocalImageGenerator_generateImage(
    JNIEnv* env, jobject, jlong handle, jstring promptValue,
    jint widthValue, jint heightValue, jint stepsValue, jfloat cfgValue, jlong seedValue) {
    Engine* engine = reinterpret_cast<Engine*>(handle);
    if (!engine || !engine->context) {
        fail(env, "Локальный движок не запущен.");
        return nullptr;
    }

    const std::string prompt = utf8(env, promptValue);
    const int width = static_cast<int>(widthValue);
    const int height = static_cast<int>(heightValue);
    const int steps = std::clamp(static_cast<int>(stepsValue), 4, 8);
    const float cfg = std::clamp(static_cast<float>(cfgValue), 1.0f, 3.0f);
    if (prompt.empty() || width != 512 || height != 512) {
        fail(env, "Для первой мобильной версии используется непустое описание и 512×512.");
        return nullptr;
    }

    std::lock_guard<std::mutex> guard(engine->mutex);
    sd_img_gen_opt_t* options = sd_img_gen_opt_create();
    if (!options) {
        fail(env, "Не удалось создать параметры генерации.");
        return nullptr;
    }

    const bool ok =
        sd_opt_set_string(options, "prompt", prompt.c_str()) == SD_STATUS_OK &&
        sd_opt_set_int(options, "width", width) == SD_STATUS_OK &&
        sd_opt_set_int(options, "height", height) == SD_STATUS_OK &&
        sd_opt_set_int(options, "sample.steps", steps) == SD_STATUS_OK &&
        sd_opt_set_string(options, "sample.method", "lcm") == SD_STATUS_OK &&
        sd_opt_set_string(options, "sample.scheduler", "lcm") == SD_STATUS_OK &&
        sd_opt_set_float(options, "sample.guidance.txt_cfg", cfg) == SD_STATUS_OK &&
        sd_opt_set_int(options, "seed", static_cast<int64_t>(seedValue)) == SD_STATUS_OK;

    if (!ok) {
        const std::string error = last_error("Параметры генерации не поддерживаются.");
        sd_opt_free(options);
        fail(env, error);
        return nullptr;
    }

    sd_result_t* result = nullptr;
    const sd_status_t status = sd_generate_image(engine->context, options, &result);
    sd_opt_free(options);
    if (status != SD_STATUS_OK || !result || sd_result_get_image_count(result) == 0) {
        const std::string error = last_error("Модель не смогла создать изображение.");
        sd_result_free(result);
        fail(env, error);
        return nullptr;
    }

    const sd_tensor_t* image = sd_result_get_image(result, 0);
    const int64_t channels = image ? sd_tensor_dim(image, 0) : 0;
    const int64_t outWidth = image ? sd_tensor_dim(image, 1) : 0;
    const int64_t outHeight = image ? sd_tensor_dim(image, 2) : 0;
    const auto* pixels = image ? static_cast<const uint8_t*>(sd_tensor_data(image)) : nullptr;
    if (!pixels || (channels != 3 && channels != 4) || outWidth != 512 || outHeight != 512) {
        sd_result_free(result);
        fail(env, "Движок вернул неподдерживаемый формат изображения.");
        return nullptr;
    }

    const size_t count = static_cast<size_t>(outWidth) * static_cast<size_t>(outHeight);
    const size_t total = 8 + count * 4;
    if (total > static_cast<size_t>(std::numeric_limits<jsize>::max())) {
        sd_result_free(result);
        fail(env, "Изображение слишком велико.");
        return nullptr;
    }

    std::vector<uint8_t> output(total);
    const int32_t w = static_cast<int32_t>(outWidth);
    const int32_t h = static_cast<int32_t>(outHeight);
    std::memcpy(output.data(), &w, sizeof(w));
    std::memcpy(output.data() + sizeof(w), &h, sizeof(h));
    uint8_t* rgba = output.data() + 8;
    for (size_t i = 0; i < count; ++i) {
        const size_t src = i * static_cast<size_t>(channels);
        const size_t dst = i * 4;
        rgba[dst] = pixels[src];
        rgba[dst + 1] = pixels[src + 1];
        rgba[dst + 2] = pixels[src + 2];
        rgba[dst + 3] = 255;
    }

    jbyteArray array = env->NewByteArray(static_cast<jsize>(output.size()));
    if (array) {
        env->SetByteArrayRegion(array, 0, static_cast<jsize>(output.size()),
                                reinterpret_cast<const jbyte*>(output.data()));
    }
    sd_result_free(result);
    return array;
}

extern "C" JNIEXPORT void JNICALL
Java_com_firemind_app_LocalImageGenerator_destroyContext(JNIEnv*, jobject, jlong handle) {
    Engine* engine = reinterpret_cast<Engine*>(handle);
    if (!engine) return;
    if (engine->context) sd_ctx_free(engine->context);
    engine->context = nullptr;
    delete engine;
}
