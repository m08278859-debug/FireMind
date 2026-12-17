package com.firemind.app

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale

private data class FireMotionModel(
    val id: String,
    val name: String,
    val provider: String,
    val configured: Boolean,
    val enabled: Boolean,
    val outputs: List<String>,
    val description: String
)

private data class FireMotionFile(
    val fileName: String,
    val mimeType: String,
    val format: String,
    val bytes: ByteArray,
    val model: String
)

class FireMotionCloudActivity : ComponentActivity() {
    private var pendingSave: FireMotionFile? = null

    private val createDocument = registerForActivityResult(
        ActivityResultContracts.CreateDocument("*/*")
    ) { uri ->
        val output = pendingSave
        pendingSave = null
        if (uri == null || output == null) return@registerForActivityResult
        try {
            contentResolver.openOutputStream(uri)?.use { it.write(output.bytes) }
                ?: throw IllegalStateException("Не удалось открыть выбранное место.")
            android.widget.Toast.makeText(this, "Файл сохранён.", android.widget.Toast.LENGTH_LONG).show()
        } catch (error: Exception) {
            android.widget.Toast.makeText(
                this,
                "Ошибка сохранения: " + (error.message ?: "неизвестная ошибка"),
                android.widget.Toast.LENGTH_LONG
            ).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val endpoint = intent.getStringExtra(EXTRA_ENDPOINT).orEmpty()
        val apiKey = intent.getStringExtra(EXTRA_API_KEY).orEmpty()
        val installId = intent.getStringExtra(EXTRA_INSTALL_ID).orEmpty()

        setContent {
            MaterialTheme {
                FireMotionCloudScreen(
                    endpoint = endpoint,
                    apiKey = apiKey,
                    installId = installId,
                    onSave = { file ->
                        pendingSave = file
                        createDocument.launch(file.fileName)
                    },
                    onOpenBlockbench = {
                        startActivity(Intent(this, AnimationActivity::class.java))
                    }
                )
            }
        }
    }

    companion object {
        const val EXTRA_ENDPOINT = "firemind.firemotion.endpoint"
        const val EXTRA_API_KEY = "firemind.firemotion.api_key"
        const val EXTRA_INSTALL_ID = "firemind.firemotion.install_id"
    }
}

@Composable
private fun FireMotionCloudScreen(
    endpoint: String,
    apiKey: String,
    installId: String,
    onSave: (FireMotionFile) -> Unit,
    onOpenBlockbench: () -> Unit
) {
    var models by remember { mutableStateOf(emptyList<FireMotionModel>()) }
    var selectedModel by remember { mutableStateOf("firemotion") }
    var prompt by remember { mutableStateOf("A person walks forward naturally, slows down, turns to the side, and waves with one hand.") }
    var duration by remember { mutableFloatStateOf(4f) }
    var format by remember { mutableStateOf("glb") }
    var loadingModels by remember { mutableStateOf(false) }
    var generating by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("Подключаю каталог облачных моделей…") }
    var generated by remember { mutableStateOf<FireMotionFile?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(endpoint, apiKey, installId) {
        if (endpoint.isBlank()) {
            status = "Сначала настрой HTTPS-адрес сервера FireMind в настройках главного экрана."
        } else {
            loadingModels = true
            status = "Проверяю доступные облачные модели…"
            try {
                models = withContext(Dispatchers.IO) {
                    requestFireMotionModels(endpoint, apiKey, installId)
                }
                selectedModel = "firemotion"
                val automatic = models.firstOrNull { it.id == "firemotion" }
                if (automatic != null && automatic.outputs.isNotEmpty() && format !in automatic.outputs) {
                    format = when {
                        "glb" in automatic.outputs -> "glb"
                        "mp4" in automatic.outputs -> "mp4"
                        else -> automatic.outputs.first()
                    }
                }
                status = if (automatic?.enabled == true) {
                    "FireMotion готова. Внутренний движок выбирается автоматически; модели работают в облаке."
                } else if (automatic?.configured == true) {
                    "Модели найдены, но выдача файлов закрыта до независимой проверки готовых кадров и 3D-материалов."
                } else {
                    "Облачные провайдеры ещё не настроены на сервере FireMind."
                }
            } catch (error: Exception) {
                status = "Не удалось получить каталог: " + (error.message ?: "проверь сервер")
            } finally {
                loadingModels = false
            }
        }
    }

    val chosenModel = models.firstOrNull { it.id == "firemotion" }
    val is3d = format != "mp4"
    val canGenerate = chosenModel?.enabled == true && prompt.isNotBlank() && !generating

    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("FIREMIND • CLOUD GENERATION", color = Color(0xFF48D9CB), fontSize = 11.sp)
            Text("FireMotion", color = Color.White, fontSize = 27.sp)
            Text(
                "Отдельная генеративная система. Модели выполняются в облаке — скачивать их веса на телефон не нужно.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )

            Text("РЕЖИМ СОЗДАНИЯ", color = Color(0xFF48D9CB), fontSize = 11.sp)
            ModelChoice(
                title = "FireMotion Auto • Режиссёр анимации",
                subtitle = "Один запрос → автоматический выбор внутренней модели → проверка доступности",
                selected = true,
                enabled = chosenModel?.enabled == true,
                onClick = { selectedModel = "firemotion" }
            )
            Text(
                "Fire 1 остаётся универсальной моделью. FireMotion — отдельная система для анимации; внутри неё Kimodo и Uthana выбираются автоматически. Платная Uthana не запускается без отдельного разрешения оператора.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )
            if (loadingModels) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CircularProgressIndicator()
                    Text("Загружаю каталог…", color = Color(0xFFADB8CA))
                }
            } else {
                Text(status, color = Color(0xFFADB8CA), fontSize = 12.sp)
                TextButton(onClick = {
                    scope.launch {
                        loadingModels = true
                        try {
                            models = withContext(Dispatchers.IO) {
                                requestFireMotionModels(endpoint, apiKey, installId)
                            }
                            status = "Каталог обновлён."
                        } catch (error: Exception) {
                            status = "Ошибка каталога: " + (error.message ?: "неизвестная ошибка")
                        } finally {
                            loadingModels = false
                        }
                    }
                }) { Text("Обновить модели", color = Color(0xFF8A6CFF)) }
            }

            Spacer(Modifier.height(2.dp))
            Text("ОПИСАНИЕ АНИМАЦИИ", color = Color(0xFF48D9CB), fontSize = 11.sp)
            OutlinedTextField(
                value = prompt,
                onValueChange = { if (it.length <= 1600) prompt = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Опиши одно движение или последовательность") },
                minLines = 3,
                maxLines = 6
            )
            Text(
                "Лучше описывать понятные нейтральные действия, темп, настроение и направление движения.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )

            Text("ФОРМАТ РЕЗУЛЬТАТА", color = Color(0xFF48D9CB), fontSize = 11.sp)
            val availableFormats = chosenModel?.outputs.orEmpty()
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if ("glb" in availableFormats) {
                    if (format == "glb") Button(onClick = { format = "glb" }) { Text("3D • GLB") }
                    else OutlinedButton(onClick = { format = "glb" }) { Text("3D • GLB") }
                }
                if ("mp4" in availableFormats) {
                    if (format == "mp4") Button(onClick = { format = "mp4" }) { Text("Видео • MP4") }
                    else OutlinedButton(onClick = { format = "mp4" }) { Text("Видео • MP4") }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if ("bvh" in availableFormats) {
                    if (format == "bvh") Button(onClick = { format = "bvh" }) { Text("BVH") }
                    else OutlinedButton(onClick = { format = "bvh" }) { Text("BVH") }
                }
                if ("fbx" in availableFormats) {
                    if (format == "fbx") Button(onClick = { format = "fbx" }) { Text("FBX • платно") }
                    else OutlinedButton(onClick = { format = "fbx" }) { Text("FBX • платно") }
                }
            }
            val maxSeconds = if (format == "fbx") 9f else 10f
            Text("Длительность: ${String.format(Locale.US, "%.1f", duration.coerceAtMost(maxSeconds))} сек", color = Color.White)
            Slider(
                value = duration.coerceAtMost(maxSeconds),
                onValueChange = { duration = it },
                valueRange = 1f..maxSeconds,
                steps = if (format == "fbx") 7 else 8
            )
            Text(
                when (format) {
                    "mp4" -> "MP4 — готовый короткий видеоклип. Это не редактируемая 3D-сцена."
                    "bvh" -> "BVH — скелетное движение для Blender и последующего ретаргетинга."
                    "fbx" -> "FBX — риггированное движение Uthana. Платный движок требует разрешения оператора."
                    else -> "GLB — 3D-файл для Blender. Модель генерирует движение, но полноценная сцена и финальный монтаж требуют отдельной сборки."
                },
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )

            Button(
                onClick = {
                    generating = true
                    generated = null
                    status = "Отправляю задание в облако…"
                    scope.launch {
                        try {
                            val result = withContext(Dispatchers.IO) {
                                requestFireMotionGeneration(
                                    endpoint = endpoint,
                                    apiKey = apiKey,
                                    installId = installId,
                                    model = selectedModel,
                                    prompt = prompt.trim(),
                                    durationSeconds = duration.coerceAtMost(if (format == "fbx") 9f else 10f),
                                    outputFormat = if (is3d) format else "mp4"
                                )
                            }
                            generated = result
                            status = "Готово: ${result.fileName}. Модель: ${result.model}."
                        } catch (error: Exception) {
                            status = "Не удалось создать файл: " + (error.message ?: "провайдер недоступен")
                        } finally {
                            generating = false
                        }
                    }
                },
                enabled = canGenerate,
                modifier = Modifier.fillMaxWidth()
            ) {
                if (generating) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CircularProgressIndicator()
                        Text("Генерирую в облаке…")
                    }
                } else {
                    Text("Создать в FireMotion")
                }
            }

            generated?.let { result ->
                Text("РЕЗУЛЬТАТ", color = Color(0xFF48D9CB), fontSize = 11.sp)
                Text("${result.fileName} · ${result.format.uppercase(Locale.ROOT)}", color = Color.White)
                Button(onClick = { onSave(result) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Сохранить файл на устройство")
                }
                if (result.format == "glb") {
                    OutlinedButton(onClick = onOpenBlockbench, modifier = Modifier.fillMaxWidth()) {
                        Text("Открыть Blockbench для дальнейшего редактирования")
                    }
                    Text(
                        "Для сложного риггинга и финального рендера открой GLB/BVH в Blender на компьютере. Сгенерированное движение может потребовать ретаргетинга и ручной правки.",
                        color = Color(0xFFADB8CA), fontSize = 11.sp
                    )
                }
            }

            Text(
                "FireMotion автоматически выбирает внутренний движок. Сейчас Kimodo и Uthana создают короткое скелетное движение, а видеорендер — короткий MP4-клип. Автоматическая сборка полноценного фильма с персонажами, лицевой анимацией, окружением, звуком, монтажом и экспортом в Source Filmmaker ещё не реализована. Непроверенные файлы не выдаются.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )
        }
    }
}

@Composable
private fun ModelChoice(
    title: String,
    subtitle: String,
    selected: Boolean,
    enabled: Boolean,
    onClick: () -> Unit
) {
    val modifier = Modifier.fillMaxWidth()
    if (selected) {
        Button(onClick = onClick, enabled = enabled, modifier = modifier) {
            Column {
                Text(title)
                Text(subtitle, fontSize = 10.sp)
            }
        }
    } else {
        OutlinedButton(onClick = onClick, enabled = enabled, modifier = modifier) {
            Column {
                Text(title)
                Text(subtitle, fontSize = 10.sp)
            }
        }
    }
}

private fun validateFireMotionEndpoint(endpoint: String): URL {
    val base = URL(endpoint.trimEnd('/'))
    require(
        base.protocol == "https" && !base.host.isNullOrBlank() &&
            base.userInfo == null && base.query == null && base.ref == null
    ) { "Разрешены только корректные HTTPS-адреса API." }
    return base
}

private fun openFireMotionConnection(
    endpoint: String,
    path: String,
    apiKey: String,
    installId: String,
    method: String
): HttpURLConnection {
    val base = validateFireMotionEndpoint(endpoint)
    val connection = URL("${base.toString().trimEnd('/')}$path").openConnection() as HttpURLConnection
    connection.requestMethod = method
    connection.connectTimeout = 20_000
    connection.readTimeout = 600_000
    connection.setRequestProperty("X-FireMind-Install-ID", installId)
    if (apiKey.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer $apiKey")
    return connection
}

private fun readFireMotionResponse(connection: HttpURLConnection, maxBytes: Int): ByteArray {
    val stream = if (connection.responseCode in 200..299) connection.inputStream else connection.errorStream
    val output = ByteArrayOutputStream()
    stream?.use { input ->
        val buffer = ByteArray(8192)
        var total = 0
        while (true) {
            val count = input.read(buffer)
            if (count < 0) break
            total += count
            require(total <= maxBytes) { "Ответ сервера слишком большой." }
            output.write(buffer, 0, count)
        }
    }
    val bytes = output.toByteArray()
    if (connection.responseCode !in 200..299) {
        val detail = runCatching { JSONObject(bytes.toString(Charsets.UTF_8)).optString("detail") }.getOrNull()
        throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "HTTP ${connection.responseCode}")
    }
    return bytes
}

private fun requestFireMotionModels(
    endpoint: String,
    apiKey: String,
    installId: String
): List<FireMotionModel> {
    require(endpoint.isNotBlank()) { "API-сервер не задан." }
    val connection = openFireMotionConnection(endpoint, "/v1/animation/models", apiKey, installId, "GET")
    try {
        val body = readFireMotionResponse(connection, 512 * 1024)
        val data = JSONObject(body.toString(Charsets.UTF_8)).getJSONArray("data")
        return (0 until data.length()).map { index ->
            val item = data.getJSONObject(index)
            val outputs = item.optJSONArray("outputs") ?: JSONArray()
            FireMotionModel(
                id = item.getString("id"),
                name = item.optString("display_name", item.getString("id")),
                provider = item.optString("provider", "unknown"),
                configured = item.optBoolean("configured"),
                enabled = item.optBoolean("enabled"),
                outputs = (0 until outputs.length()).map { outputs.getString(it) },
                description = item.optString("description", "")
            )
        }
    } finally {
        connection.disconnect()
    }
}

private fun requestFireMotionGeneration(
    endpoint: String,
    apiKey: String,
    installId: String,
    model: String,
    prompt: String,
    durationSeconds: Float,
    outputFormat: String
): FireMotionFile {
    require(prompt.isNotBlank() && prompt.length <= 1600) { "Опиши движение (до 1600 символов)." }
    val connection = openFireMotionConnection(endpoint, "/v1/animation/generate", apiKey, installId, "POST")
    try {
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json")
        val payload = JSONObject()
            .put("model", model)
            .put("prompt", prompt)
            .put("duration_seconds", durationSeconds.toDouble())
            .put("output_format", outputFormat)
        connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }

        val body = readFireMotionResponse(connection, 42 * 1024 * 1024)
        val response = JSONObject(body.toString(Charsets.UTF_8))
        val encoded = response.getString("content_base64")
        val bytes = android.util.Base64.decode(encoded, android.util.Base64.DEFAULT)
        require(bytes.isNotEmpty() && bytes.size <= 30 * 1024 * 1024) { "Полученный файл пустой или слишком большой." }
        val format = response.getString("format")
        val mime = response.getString("mime_type")
        val fileName = response.optString("file_name", "FireMotion-result.$format")
        val expected = when (format) {
            "glb" -> "model/gltf-binary"
            "bvh" -> "text/plain"
            "mp4" -> "video/mp4"
            "fbx" -> "application/octet-stream"
            else -> throw IllegalStateException("Формат результата не поддерживается.")
        }
        require(mime == expected) { "Сервер вернул неожиданный MIME-тип." }
        return FireMotionFile(
            fileName = File(fileName).name.take(120).ifBlank { "FireMotion-result.$format" },
            mimeType = mime,
            format = format,
            bytes = bytes,
            model = response.optString("model", model)
        )
    } finally {
        connection.disconnect()
    }
}
