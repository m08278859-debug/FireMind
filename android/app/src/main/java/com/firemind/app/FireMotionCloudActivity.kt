package com.firemind.app

import android.content.Context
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
import java.security.MessageDigest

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
        ActivityResultContracts.CreateDocument("text/plain")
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
    onSave: (FireMotionFile) -> Unit
) {
    var models by remember { mutableStateOf(emptyList<FireMotionModel>()) }
    var selectedModel by remember { mutableStateOf("kimodo-3d") }
    var prompt by remember { mutableStateOf("A person walks forward naturally, slows down, turns to the side, and waves with one hand.") }
    var duration by remember { mutableFloatStateOf(4f) }
    var format by remember { mutableStateOf("bvh") }
    var networkSummary by remember { mutableStateOf("P2P-сеть ещё не проверена.") }
    var loadingModels by remember { mutableStateOf(false) }
    var generating by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("Подключаю P2P-сеть вычислительных узлов…") }
    var generated by remember { mutableStateOf<FireMotionFile?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(endpoint, apiKey, installId) {
        if (endpoint.isBlank()) {
            status = "Сначала настрой HTTPS-адрес сервера FireMind в настройках главного экрана."
        } else {
            loadingModels = true
            status = "Проверяю добровольные P2P-узлы…"
            try {
                val catalog = withContext(Dispatchers.IO) {
                    requestFireMotionModels(endpoint, apiKey, installId)
                }
                models = catalog.first
                networkSummary = catalog.second
                selectedModel = models.firstOrNull { it.enabled }?.id ?: "kimodo-3d"
                format = "bvh"
                status = if (models.any { it.enabled }) {
                    "Найден совместимый P2P-узел. Модель работает на компьютере участника сети."
                } else {
                    "Совместимых P2P-узлов пока нет. Для генерации должен работать доверенный Kimodo worker."
                }
            } catch (error: Exception) {
                status = "Не удалось получить каталог: " + (error.message ?: "проверь сервер")
            } finally {
                loadingModels = false
            }
        }
    }

    val chosenModel = models.firstOrNull { it.id == selectedModel }
    val canGenerate = chosenModel?.enabled == true && prompt.isNotBlank() && !generating

    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("FIREMIND • P2P COMPUTE NETWORK", color = Color(0xFF48D9CB), fontSize = 11.sp)
            Text("FireMotion", color = Color.White, fontSize = 27.sp)
            Text(
                "Отдельная генеративная система. Вычисления выполняют добровольные узлы с установленной моделью. На телефон веса не скачиваются.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )

            Text("МОДЕЛИ", color = Color(0xFF48D9CB), fontSize = 11.sp)
            ModelChoice(
                title = "Kimodo v1.2 • P2P 3D Motion",
                subtitle = "Текст → BVH-скелет • NVIDIA Kimodo • обработка на узлах сети",
                selected = selectedModel == "kimodo-3d",
                enabled = models.any { it.id == "kimodo-3d" && it.enabled },
                onClick = { selectedModel = "kimodo-3d"; format = "bvh"; generated = null }
            )
            if (loadingModels) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CircularProgressIndicator()
                    Text("Проверяю узлы P2P…", color = Color(0xFFADB8CA))
                }
            } else {
                Text(status, color = Color(0xFFADB8CA), fontSize = 12.sp)
                TextButton(onClick = {
                    scope.launch {
                        loadingModels = true
                        try {
                            val catalog = withContext(Dispatchers.IO) {
                                requestFireMotionModels(endpoint, apiKey, installId)
                            }
                            models = catalog.first
                            networkSummary = catalog.second
                            status = if (models.any { it.enabled }) "P2P-узел доступен." else "Ожидается совместимый P2P-узел."
                        } catch (error: Exception) {
                            status = "Ошибка каталога: " + (error.message ?: "неизвестная ошибка")
                        } finally {
                            loadingModels = false
                        }
                    }
                }) { Text("Обновить P2P-узлы", color = Color(0xFF8A6CFF)) }
            }
            Text(networkSummary, color = Color(0xFFADB8CA), fontSize = 11.sp)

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

            Text("Длительность: " + String.format(Locale.US, "%.1f", duration) + " сек", color = Color.White)
            Slider(value = duration, onValueChange = { duration = it }, valueRange = 1f..10f, steps = 8)
            Text("Формат результата: BVH", color = Color(0xFF48D9CB), fontSize = 12.sp)
            Text(
                "BVH содержит скелетное движение. Его можно импортировать в Blender; перенос на собственный персонаж требует подходящего рига и настройки retargeting.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )

            Button(
                onClick = {
                    generating = true
                    generated = null
                    status = "Отправляю задание добровольным P2P-узлам…"
                    scope.launch {
                        try {
                            val result = withContext(Dispatchers.IO) {
                                requestFireMotionGeneration(
                                    endpoint = endpoint,
                                    apiKey = apiKey,
                                    installId = installId,
                                    model = selectedModel,
                                    prompt = prompt.trim(),
                                    durationSeconds = duration.coerceAtMost(10f),
                                    outputFormat = "bvh"
                                )
                            }
                            generated = result
                            status = "Готово: " + result.fileName + ". Модель: " + result.model + "."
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
                        Text("P2P-узел создаёт анимацию…")
                    }
                } else {
                    Text("Создать в FireMotion")
                }
            }

            generated?.let { result ->
                Text("РЕЗУЛЬТАТ", color = Color(0xFF48D9CB), fontSize = 11.sp)
                Text(result.fileName + " · " + result.format.uppercase(Locale.ROOT), color = Color.White)
                Button(onClick = { onSave(result) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Сохранить BVH для Blender")
                }
                Text(
                    "Импортируй BVH в Blender. Для анимации собственного персонажа потребуется retargeting. Blockbench остаётся редактором моделей, но прямой импорт BVH пока не поддерживается.",
                    color = Color(0xFFADB8CA), fontSize = 11.sp
                )
            }

            Text(
                "Важно: Kimodo создаёт скелетное движение, а не готового героя или целый фильм. Мимика, физика сцены, автоматический перенос на любой персонаж и экспорт в Source Filmmaker пока не реализованы.",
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
): Pair<List<FireMotionModel>, String> {
    require(endpoint.isNotBlank()) { "API-сервер не задан." }
    val connection = openFireMotionConnection(endpoint, "/v1/animation/models", apiKey, installId, "GET")
    try {
        val body = readFireMotionResponse(connection, 512 * 1024)
        val root = JSONObject(body.toString(Charsets.UTF_8))
        val data = root.getJSONArray("data")
        val models = (0 until data.length()).map { index ->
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
        val p2p = root.optJSONObject("p2p")
        val workers = p2p?.optInt("online_workers", 0) ?: 0
        val queued = p2p?.optInt("queued_jobs", 0) ?: 0
        val transport = p2p?.optString("transport", "unknown") ?: "unknown"
        val summary = "P2P: узлов онлайн — " + workers + " · заданий в очереди — " + queued + " · " + transport
        return Pair(models, summary)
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
    require(model == "kimodo-3d" && outputFormat == "bvh") {
        "В текущей P2P-версии поддерживается только Kimodo BVH."
    }

    val createConnection = openFireMotionConnection(endpoint, "/v1/animation/generate", apiKey, installId, "POST")
    val jobId = try {
        createConnection.doOutput = true
        createConnection.setRequestProperty("Content-Type", "application/json")
        val payload = JSONObject()
            .put("model", model)
            .put("prompt", prompt)
            .put("duration_seconds", durationSeconds.toDouble())
            .put("output_format", "bvh")
        createConnection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
        val body = readFireMotionResponse(createConnection, 256 * 1024)
        JSONObject(body.toString(Charsets.UTF_8)).getString("job_id")
    } finally {
        createConnection.disconnect()
    }

    // The coordinator polls the worker queue; inference is performed by the volunteer peer.
    repeat(900) {
        Thread.sleep(2_000)
        val statusConnection = openFireMotionConnection(
            endpoint, "/v1/animation/jobs/" + jobId, apiKey, installId, "GET"
        )
        try {
            val body = readFireMotionResponse(statusConnection, 36 * 1024 * 1024)
            val response = JSONObject(body.toString(Charsets.UTF_8))
            when (response.getString("status")) {
                "queued", "running" -> Unit
                "failed", "cancelled" -> {
                    val reason = response.optString("error")
                        .ifBlank { "Совместимый P2P-узел не смог выполнить задание." }
                    throw IllegalStateException(reason)
                }
                "completed" -> {
                    val encoded = response.getString("content_base64")
                    val bytes = android.util.Base64.decode(encoded, android.util.Base64.DEFAULT)
                    require(bytes.isNotEmpty() && bytes.size <= 24 * 1024 * 1024) {
                        "Полученный BVH пустой или слишком большой."
                    }
                    val expectedSha = response.getString("sha256")
                    val actualSha = MessageDigest.getInstance("SHA-256").digest(bytes)
                        .joinToString("") { "%02x".format(it.toInt() and 0xFF) }
                    require(actualSha.equals(expectedSha, ignoreCase = true)) {
                        "Контрольная сумма BVH не совпала."
                    }
                    require(bytes.toString(Charsets.UTF_8).trimStart().startsWith("HIERARCHY")) {
                        "Узел вернул файл, который не похож на BVH."
                    }
                    return FireMotionFile(
                        fileName = "FireMotion-" + jobId + ".bvh",
                        mimeType = "text/plain",
                        format = "bvh",
                        bytes = bytes,
                        model = response.optString("model", model)
                    )
                }
                else -> throw IllegalStateException("Неизвестный статус P2P-задания.")
            }
        } finally {
            statusConnection.disconnect()
        }
    }
    throw IllegalStateException("Время ожидания P2P-задания истекло. Проверь, работает ли узел.")
}
