package com.firemind.app

import android.os.Bundle
import android.net.Uri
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
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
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
    val jobId: String,
    val fileName: String,
    val mimeType: String,
    val format: String,
    val model: String
)

class FireMotionCloudActivity : ComponentActivity() {
    private var pendingSave: FireMotionFile? = null
    private var apiEndpoint: String = ""
    private var apiKeyValue: String = ""
    private var installationId: String = ""
    private val saveScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    private val createDocument = registerForActivityResult(
        ActivityResultContracts.CreateDocument("*/*")
    ) { uri ->
        val output = pendingSave
        pendingSave = null
        if (uri == null || output == null) return@registerForActivityResult
        saveScope.launch {
            try {
                withContext(Dispatchers.IO) {
                    downloadFireMotionResult(
                        endpoint = apiEndpoint,
                        apiKey = apiKeyValue,
                        installId = installationId,
                        jobId = output.jobId,
                        targetUri = uri,
                        resolver = contentResolver,
                        expectedMimeType = output.mimeType
                    )
                }
                android.widget.Toast.makeText(this@FireMotionCloudActivity, "Файл сохранён.", android.widget.Toast.LENGTH_LONG).show()
            } catch (error: Exception) {
                android.widget.Toast.makeText(
                    this@FireMotionCloudActivity,
                    "Ошибка скачивания: " + (error.message ?: "неизвестная ошибка"),
                    android.widget.Toast.LENGTH_LONG
                ).show()
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        apiEndpoint = intent.getStringExtra(EXTRA_ENDPOINT).orEmpty()
        apiKeyValue = intent.getStringExtra(EXTRA_API_KEY).orEmpty()
        installationId = intent.getStringExtra(EXTRA_INSTALL_ID).orEmpty()

        val jobPreferences = getSharedPreferences("firemotion_jobs", MODE_PRIVATE)
        val savedJobId = jobPreferences.getString("pending_job_id", null)
        setContent {
            MaterialTheme {
                FireMotionCloudScreen(
                    endpoint = apiEndpoint,
                    apiKey = apiKeyValue,
                    installId = installationId,
                    resumeJobId = savedJobId,
                    onJobSubmitted = { jobId ->
                        jobPreferences.edit().putString("pending_job_id", jobId).apply()
                    },
                    onJobFinished = {
                        jobPreferences.edit().remove("pending_job_id").apply()
                    },
                    onSave = { file ->
                        pendingSave = file
                        createDocument.launch(file.fileName)
                    },
                )
            }
        }
    }

    override fun onDestroy() {
        saveScope.cancel()
        super.onDestroy()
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
    resumeJobId: String?,
    onJobSubmitted: (String) -> Unit,
    onJobFinished: () -> Unit,
    onSave: (FireMotionFile) -> Unit,
) {
    var models by remember { mutableStateOf(emptyList<FireMotionModel>()) }
    var selectedModel by remember { mutableStateOf("firemotion") }
    var prompt by remember { mutableStateOf("СЦЕНА 1 — НОЧНОЙ ЛЕС\nRaven: Где выход?\nNova: Смотри, впереди светится портал!\nRaven осматривает портал и осторожно подходит к нему.\n\nСЦЕНА 2 — СТАРАЯ ЛАБОРАТОРИЯ\nNova открывает дверь и осматривает компьютер.\nNova: Я нашла управление!\nRaven активирует панель, и портал за спиной начинает светиться.") }
    var duration by remember { mutableFloatStateOf(5f) }
    var format by remember { mutableStateOf("mp4") }
    var loadingModels by remember { mutableStateOf(false) }
    var generating by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("Проверяю FireMotion на сервере…") }
    var generated by remember { mutableStateOf<FireMotionFile?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(endpoint, apiKey, installId) {
        if (endpoint.isBlank()) {
            status = "Сначала настрой HTTPS-адрес сервера FireMind в настройках главного экрана."
        } else {
            loadingModels = true
            status = "Проверяю бесплатный Blender-рендер на сервере…"
            try {
                models = withContext(Dispatchers.IO) {
                    requestFireMotionModels(endpoint, apiKey, installId)
                }
                selectedModel = "firemotion"
                val automatic = models.firstOrNull { it.id == "firemotion" }
                if (automatic != null && automatic.outputs.isNotEmpty() && format !in automatic.outputs) {
                    format = automatic.outputs.firstOrNull { it == "mp4" } ?: automatic.outputs.first()
                }
                status = if (automatic?.enabled == true) {
                    "Бесплатный FireMotion готов. Blender выполняет рендер на сервере; платные API не используются."
                } else if (automatic?.configured == true) {
                    "Blender найден, но выдача пока закрыта настройками production или проверки безопасности."
                } else {
                    "На сервере FireMind не найден Blender или ffprobe. Установи их в backend-контейнер."
                }
                if (!resumeJobId.isNullOrBlank()) {
                    generating = true
                    status = "Нашёл сохранённое задание. Проверяю его состояние на сервере…"
                    try {
                        val resumed = pollFireMotionJob(
                            endpoint, apiKey, installId, resumeJobId,
                            onStatus = { status = it },
                            onTerminalFailure = onJobFinished
                        )
                        generated = resumed
                        onJobFinished()
                        status = "Готово: ${resumed.fileName}. Можно скачать на телефон."
                    } catch (error: Exception) {
                        status = "Состояние задания: " + (error.message ?: "проверь соединение и сервер")
                    } finally {
                        generating = false
                    }
                }
            } catch (error: Exception) {
                status = "Не удалось проверить сервер: " + (error.message ?: "проверь соединение")
            } finally {
                loadingModels = false
            }
        }
    }

    val chosenModel = models.firstOrNull { it.id == "firemotion" }
    val canGenerate = chosenModel?.enabled == true && prompt.isNotBlank() && !generating

    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("FIREMIND • FREE SELF-HOSTED STUDIO", color = Color(0xFF48D9CB), fontSize = 11.sp)
            Text("FireMotion", color = Color.White, fontSize = 27.sp)
            Text(
                "SprongMotion генерирует движения на CPU сервера, Blender собирает сцену и рендерит видео. Веса моделей не скачиваются на телефон. ZIP проекта содержит анимированный .bbmodel для Blockbench и полную сцену .blend для Blender.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )

            Text("РЕЖИМ СОЗДАНИЯ", color = Color(0xFF48D9CB), fontSize = 11.sp)
            ModelChoice(
                title = "FireMotion Auto • Режиссёр анимации",
                subtitle = "Один запрос → персонаж, студия, свет, камера и движение → MP4",
                selected = true,
                enabled = chosenModel?.enabled == true,
                onClick = { selectedModel = "firemotion" }
            )
            Text(
                "Fire 1 — универсальная модель. FireMotion не использует платные API, Replicate или Hugging Face Inference. Рендер идёт на собственном сервере Blender; стоимость хостинга зависит от владельца сервера.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )
            if (loadingModels) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CircularProgressIndicator()
                    Text("Проверяю сервер…", color = Color(0xFFADB8CA))
                }
            } else {
                Text(status, color = Color(0xFFADB8CA), fontSize = 12.sp)
                chosenModel?.description?.takeIf { it.isNotBlank() }?.let {
                    Text(it, color = Color(0xFFADB8CA), fontSize = 11.sp)
                }
                TextButton(onClick = {
                    scope.launch {
                        loadingModels = true
                        try {
                            models = withContext(Dispatchers.IO) {
                                requestFireMotionModels(endpoint, apiKey, installId)
                            }
                            status = "Статус сервера обновлён."
                        } catch (error: Exception) {
                            status = "Ошибка каталога: " + (error.message ?: "неизвестная ошибка")
                        } finally {
                            loadingModels = false
                        }
                    }
                }) { Text("Проверить сервер", color = Color(0xFF8A6CFF)) }
            }

            Spacer(Modifier.height(2.dp))
            Text("СЦЕНАРИЙ РОЛИКА", color = Color(0xFF48D9CB), fontSize = 11.sp)
            OutlinedTextField(
                value = prompt,
                onValueChange = { if (it.length <= 8000) prompt = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Напиши сцены, действия персонажей и реплики") },
                minLines = 5,
                maxLines = 10
            )
            Text(
                "Пиши сценарий как для мультфильма: «СЦЕНА 1 — место», затем действия и реплики с именами (Raven: …, Nova: …). FireMotion выделяет планы, ракурсы и движение камеры, до двух героев, выражения, встроенный реквизит (двери, порталы, сундуки, компьютеры) и субтитры. Новая история создаёт собственную раскадровку и цветовую тему. До 8000 символов; исполняемый код и внешние модели не загружаются.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )

            Text("РЕЗУЛЬТАТ", color = Color(0xFF48D9CB), fontSize = 11.sp)
            val availableFormats = chosenModel?.outputs.orEmpty()
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if ("mp4" in availableFormats) {
                    if (format == "mp4") Button(onClick = { format = "mp4" }) { Text("Видео • MP4") }
                    else OutlinedButton(onClick = { format = "mp4" }) { Text("Видео • MP4") }
                }
                if ("project-zip" in availableFormats) {
                    if (format == "project-zip") Button(onClick = { format = "project-zip" }) { Text("Проект • ZIP") }
                    else OutlinedButton(onClick = { format = "project-zip" }) { Text("Проект • ZIP") }
                }
            }
            val durationLabel = when {
                duration >= 3600f -> "1 час"
                duration >= 60f -> "${(duration / 60f).toInt()} мин"
                else -> "${duration.toInt()} сек"
            }
            Text("Длительность ролика: $durationLabel (максимум 1 час)", color = Color.White)
            Slider(
                value = duration.coerceIn(2f, 3600f),
                onValueChange = { duration = it },
                valueRange = 2f..3600f,
                steps = 0
            )
            Text(
                if (format == "project-zip")
                    "ZIP включает MP4, полную сцену Blender (.blend), анимированную блочную модель с костями и ключами (.bbmodel), статическую копию сетки OBJ/MTL, раскадровку и инструкции."
                else
                    "MP4 • 1280×720 • 24 кадра/с. До 1 часа видео; сервер выполняет задание не более 30 часов.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )

            Button(
                onClick = {
                    generating = true
                    generated = null
                    status = "Создаю 3D-сцену и рендерю видео на сервере…"
                    scope.launch {
                        try {
                            val jobId = withContext(Dispatchers.IO) {
                                submitFireMotionJob(
                                    endpoint = endpoint,
                                    apiKey = apiKey,
                                    installId = installId,
                                    model = selectedModel,
                                    prompt = prompt.trim(),
                                    durationSeconds = duration.coerceIn(2f, 3600f),
                                    outputFormat = format
                                )
                            }
                            onJobSubmitted(jobId)
                            status = "Задание $jobId поставлено в очередь. Сервер может выполнять его до 30 часов."
                            val result = pollFireMotionJob(
                                endpoint = endpoint,
                                apiKey = apiKey,
                                installId = installId,
                                jobId = jobId,
                                onStatus = { status = it },
                                onTerminalFailure = onJobFinished
                            )
                            generated = result
                            onJobFinished()
                            status = "Готово: ${result.fileName}. Нажми «Сохранить», чтобы потоково скачать файл."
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
                        Text("Blender рендерит…")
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
                if (result.format == "project-zip") {
                    Text(
                        "Открой firemotion_scene.blend в Blender для редактирования рига и анимации. OBJ/MTL можно импортировать в Blockbench для изменения статической модели; в архиве также есть MP4 и раскадровка.",
                        color = Color(0xFFADB8CA), fontSize = 11.sp
                    )
                } else {
                    Text(
                        "Файл хранится на сервере до скачивания. Загрузка идёт потоково прямо в выбранное место, без хранения целого видео в оперативной памяти.",
                        color = Color(0xFFADB8CA), fontSize = 11.sp
                    )
                }
            }

            Text(
                "Сценарий задаёт разные планы, окружения, ракурсы, действия и субтитры. Пока используется один стилизованный персонаж и ограниченные процедурные циклы; это ещё не генеративный AI-кинотеатр с полноценной актёрской мимикой, речью, музыкой и несколькими независимо действующими героями.",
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
    connection.readTimeout = 120_000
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

private fun submitFireMotionJob(
    endpoint: String,
    apiKey: String,
    installId: String,
    model: String,
    prompt: String,
    durationSeconds: Float,
    outputFormat: String
): String {
    require(prompt.isNotBlank() && prompt.length <= 8000) { "Сценарий должен содержать не более 8000 символов." }
    require(durationSeconds in 2f..3600f) { "Максимальная длительность ролика — 1 час." }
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
        val body = readFireMotionResponse(connection, 512 * 1024)
        val response = JSONObject(body.toString(Charsets.UTF_8))
        val jobId = response.optString("job_id")
        require(jobId.matches(Regex("[0-9a-f]{32}"))) { "Сервер вернул некорректный номер задания." }
        return jobId
    } finally {
        connection.disconnect()
    }
}

private fun fetchFireMotionJobStatus(
    endpoint: String,
    apiKey: String,
    installId: String,
    jobId: String
): JSONObject {
    val connection = openFireMotionConnection(
        endpoint, "/v1/animation/jobs/$jobId", apiKey, installId, "GET"
    )
    try {
        val body = readFireMotionResponse(connection, 512 * 1024)
        return JSONObject(body.toString(Charsets.UTF_8))
    } finally {
        connection.disconnect()
    }
}

private suspend fun pollFireMotionJob(
    endpoint: String,
    apiKey: String,
    installId: String,
    jobId: String,
    onStatus: (String) -> Unit,
    onTerminalFailure: () -> Unit = {}
): FireMotionFile {
    val deadline = System.currentTimeMillis() + 30L * 60L * 60L * 1000L
    while (System.currentTimeMillis() < deadline) {
        val response = withContext(Dispatchers.IO) {
            fetchFireMotionJobStatus(endpoint, apiKey, installId, jobId)
        }
        when (response.optString("status")) {
            "queued" -> onStatus("Задание в очереди сервера. Модели на телефон не скачиваются.")
            "running" -> onStatus("FireMotion создаёт ролик на сервере. Максимальное время задания — 30 часов.")
            "completed" -> {
                val format = response.optString("output_format")
                val mime = response.optString("mime_type")
                val expected = when (format) {
                    "mp4" -> "video/mp4"
                    "project-zip" -> "application/zip"
                    else -> throw IllegalStateException("Сервер вернул неподдерживаемый формат.")
                }
                require(mime == expected) { "Сервер вернул неожиданный MIME-тип." }
                val name = response.optString("file_name", "FireMotion-result.$format")
                return FireMotionFile(
                    jobId = jobId,
                    fileName = File(name).name.take(120).ifBlank { "FireMotion-result.$format" },
                    mimeType = mime,
                    format = format,
                    model = "firemotion-server"
                )
            }
            "failed" -> {
                onTerminalFailure()
                throw IllegalStateException(
                    response.optString("error").ifBlank { "Сервер не смог завершить рендер." }
                )
            }
            "expired" -> {
                onTerminalFailure()
                throw IllegalStateException("Срок хранения готового файла истёк (7 дней).")
            }
            else -> throw IllegalStateException("Неизвестный статус задания FireMotion.")
        }
        delay(10_000)
    }
    throw IllegalStateException("Истекло максимальное время ожидания задания (30 часов).")
}

private fun downloadFireMotionResult(
    endpoint: String,
    apiKey: String,
    installId: String,
    jobId: String,
    targetUri: Uri,
    resolver: android.content.ContentResolver,
    expectedMimeType: String
) {
    val connection = openFireMotionConnection(
        endpoint, "/v1/animation/jobs/$jobId/download", apiKey, installId, "GET"
    )
    try {
        val code = connection.responseCode
        if (code !in 200..299) {
            val errorBody = readFireMotionResponse(connection, 512 * 1024)
            val detail = runCatching {
                JSONObject(errorBody.toString(Charsets.UTF_8)).optString("detail")
            }.getOrNull()
            throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "HTTP $code")
        }

        val actualMime = connection.contentType?.substringBefore(";")?.trim().orEmpty()
        require(actualMime == expectedMimeType) { "Сервер вернул неожиданный тип файла." }
        val expectedLength = connection.contentLengthLong
        if (expectedLength > 4L * 1024L * 1024L * 1024L) {
            throw IllegalStateException("Файл превышает лимит FireMotion в 4 ГБ.")
        }
        val output = resolver.openOutputStream(targetUri, "w")
            ?: throw IllegalStateException("Не удалось открыть выбранное место для сохранения.")
        var total = 0L
        var completed = false
        try {
            connection.inputStream.use { input ->
                output.use { destination ->
                    val buffer = ByteArray(128 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        if (total > 4L * 1024L * 1024L * 1024L) {
                            throw IllegalStateException("Файл превышает лимит FireMotion в 4 ГБ.")
                        }
                        destination.write(buffer, 0, count)
                    }
                    destination.flush()
                }
            }
            require(total > 0L && (expectedLength < 0L || total == expectedLength)) {
                "Скачивание завершилось не полностью."
            }
            completed = true
        } finally {
            if (!completed) runCatching { resolver.delete(targetUri, null, null) }
        }
    } finally {
        connection.disconnect()
    }
}
