package com.firemind.app

import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

private const val MODEL_ID_KEY = "dreamshaper_download_id"
private const val TAESD_ID_KEY = "taesd_download_id"
private const val MODEL_COMPLETE_KEY = "dreamshaper_download_complete"
private const val MODEL_FILE_NAME = "DreamShaper8_LCM_q4_0.gguf"
private const val TAESD_FILE_NAME = "taesd_decoder.safetensors"
private const val MODEL_MIN_BYTES = 1_600_000_000L
private const val TAESD_MIN_BYTES = 4_000_000L
private const val MODEL_URL =
    "https://huggingface.co/haven-ai-companion/dreamshaper8-lcm-gguf/resolve/main/DreamShaper8_LCM_q4_0.gguf"
private const val TAESD_URL =
    "https://huggingface.co/madebyollin/taesd/resolve/44c14a1305d1d29d2814d559cbd3def8159dae5e/taesd_decoder.safetensors"
private const val MODEL_PAGE = "https://huggingface.co/haven-ai-companion/dreamshaper8-lcm-gguf"
private const val TAESD_SHA256 = "f0fb51dd10d41c26612c070fa0b52ea0215a5ff90792134b4971109dd713c019"

private data class DownloadSnapshot(
    val found: Boolean,
    val status: Int = DownloadManager.STATUS_FAILED,
    val downloaded: Long = 0L,
    val total: Long = -1L,
    val reason: Int = 0
)

class LocalImageGenerationActivity : ComponentActivity() {
    private lateinit var modelFile: File
    private lateinit var taesdFile: File
    private val engineLock = ReentrantLock()
    private var nativeHandle = 0L
    private var pendingPng: ByteArray? = null

    private val saveImage = registerForActivityResult(
        ActivityResultContracts.CreateDocument("image/png")
    ) { uri ->
        val bytes = pendingPng
        pendingPng = null
        if (uri == null || bytes == null) return@registerForActivityResult
        try {
            contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                ?: throw IllegalStateException("Не удалось открыть выбранное место.")
            android.widget.Toast.makeText(this, "PNG сохранён.", android.widget.Toast.LENGTH_SHORT).show()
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
        val modelDirectory = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir
        modelDirectory.mkdirs()
        modelFile = File(modelDirectory, MODEL_FILE_NAME)
        taesdFile = File(modelDirectory, TAESD_FILE_NAME)

        val prefs = getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
        val initialModelId = prefs.getLong(MODEL_ID_KEY, -1L)
        val initialTaesdId = prefs.getLong(TAESD_ID_KEY, -1L)
        val initiallyReady = validModelFiles()

        setContent {
            MaterialTheme {
                LocalImageGenerationScreen(
                    initialReady = initiallyReady,
                    initialModelId = initialModelId,
                    initialTaesdId = initialTaesdId,
                    queryDownload = ::queryDownload,
                    startDownloads = ::startDownloads,
                    clearDownloadIds = {
                        prefs.edit().remove(MODEL_ID_KEY).remove(TAESD_ID_KEY).apply()
                    },
                    onModelDownloadCompleted = ::markModelDownloadCompleted,
                    validateDownloadedFiles = ::validModelFiles,
                    onOpenModelPage = {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(MODEL_PAGE)))
                    },
                    onGenerate = ::generateImage,
                    onSave = ::saveGeneratedImage
                )
            }
        }
    }

    private fun modelFileMarkedComplete(): Boolean {
        val prefs = getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
        return prefs.getBoolean(MODEL_COMPLETE_KEY, false) &&
            modelFile.isFile && modelFile.length() >= MODEL_MIN_BYTES
    }

    private fun validTaesdDecoder(): Boolean {
        if (!taesdFile.isFile || taesdFile.length() < TAESD_MIN_BYTES) return false
        return try {
            val digest = MessageDigest.getInstance("SHA-256")
            taesdFile.inputStream().buffered().use { input ->
                val buffer = ByteArray(8192)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    digest.update(buffer, 0, count)
                }
            }
            val actual = digest.digest().joinToString("") { byte ->
                "%02x".format(byte.toInt() and 0xFF)
            }
            actual == TAESD_SHA256
        } catch (_: Exception) {
            false
        }
    }

    private fun markModelDownloadCompleted(): Boolean {
        val complete = modelFile.isFile && modelFile.length() >= MODEL_MIN_BYTES
        getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
            .edit().putBoolean(MODEL_COMPLETE_KEY, complete).apply()
        return complete
    }

    private fun validModelFiles(): Boolean = modelFileMarkedComplete() && validTaesdDecoder()

    private fun enqueueDownload(url: String, title: String, fileName: String): Long {
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val request = DownloadManager.Request(Uri.parse(url))
            .setTitle(title)
            .setDescription("Загрузка по Wi-Fi. Файлы нужны только для локальной генерации.")
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setAllowedNetworkTypes(DownloadManager.Request.NETWORK_WIFI)
            .setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, fileName)
        return manager.enqueue(request)
    }

    private fun startDownloads(): Pair<Long, Long> {
        val modelComplete = modelFileMarkedComplete()
        if (!modelComplete) {
            if (modelFile.exists()) modelFile.delete()
            getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
                .edit().putBoolean(MODEL_COMPLETE_KEY, false).apply()
        }
        val taesdComplete = validTaesdDecoder()
        if (!taesdComplete && taesdFile.exists()) taesdFile.delete()

        val modelId = if (modelComplete) {
            -1L
        } else {
            enqueueDownload(MODEL_URL, "FireMind — DreamShaper 8 LCM", MODEL_FILE_NAME)
        }
        val taesdId = if (taesdComplete) {
            -1L
        } else {
            enqueueDownload(TAESD_URL, "FireMind — TAESD decoder", TAESD_FILE_NAME)
        }
        val prefs = getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
        prefs.edit().putLong(MODEL_ID_KEY, modelId).putLong(TAESD_ID_KEY, taesdId).apply()
        return modelId to taesdId
    }

    private fun queryDownload(id: Long): DownloadSnapshot {
        if (id <= 0L) return DownloadSnapshot(true, DownloadManager.STATUS_SUCCESSFUL)
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val cursor = manager.query(DownloadManager.Query().setFilterById(id))
            ?: return DownloadSnapshot(false)
        cursor.use {
            if (!it.moveToFirst()) return DownloadSnapshot(false)
            return DownloadSnapshot(
                found = true,
                status = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)),
                downloaded = it.getLong(it.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)),
                total = it.getLong(it.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)),
                reason = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON))
            )
        }
    }

    private suspend fun generateImage(prompt: String): ByteArray = withContext(Dispatchers.IO) {
        require(validModelFiles()) { "Сначала скачай обе части модели." }
        engineLock.withLock {
            if (nativeHandle == 0L) {
                nativeHandle = LocalImageGenerator.createContext(
                    modelFile.absolutePath,
                    taesdFile.absolutePath,
                    Runtime.getRuntime().availableProcessors().coerceIn(2, 4)
                )
            }
            check(nativeHandle != 0L) { "Не удалось запустить локальный движок." }
            val raw = LocalImageGenerator.generateImage(
                nativeHandle, prompt, 512, 512, 6, 1.5f, -1L
            )
            require(raw.size > 8) { "Движок вернул пустое изображение." }

            val buffer = ByteBuffer.wrap(raw).order(ByteOrder.nativeOrder())
            val width = buffer.int
            val height = buffer.int
            require(width == 512 && height == 512 && buffer.remaining() == width * height * 4) {
                "Получен неверный формат изображения."
            }

            val rgba = ByteArray(buffer.remaining())
            buffer.get(rgba)
            val colors = IntArray(width * height)
            for (index in colors.indices) {
                val offset = index * 4
                val red = rgba[offset].toInt() and 0xFF
                val green = rgba[offset + 1].toInt() and 0xFF
                val blue = rgba[offset + 2].toInt() and 0xFF
                val alpha = rgba[offset + 3].toInt() and 0xFF
                colors[index] = (alpha shl 24) or (red shl 16) or (green shl 8) or blue
            }
            val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            bitmap.setPixels(colors, 0, width, 0, 0, width, height)
            ByteArrayOutputStream().use { output ->
                check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, output)) {
                    "Не удалось подготовить PNG."
                }
                output.toByteArray()
            }
        }
    }

    private fun saveGeneratedImage(bytes: ByteArray) {
        pendingPng = bytes
        saveImage.launch("FireMind-image-${System.currentTimeMillis()}.png")
    }

    override fun onDestroy() {
        Thread {
            engineLock.withLock {
                val handle = nativeHandle
                nativeHandle = 0L
                if (handle != 0L) runCatching { LocalImageGenerator.destroyContext(handle) }
            }
        }.start()
        super.onDestroy()
    }
}

@Composable
private fun LocalImageGenerationScreen(
    initialReady: Boolean,
    initialModelId: Long,
    initialTaesdId: Long,
    queryDownload: (Long) -> DownloadSnapshot,
    startDownloads: () -> Pair<Long, Long>,
    clearDownloadIds: () -> Unit,
    onModelDownloadCompleted: () -> Boolean,
    validateDownloadedFiles: () -> Boolean,
    onOpenModelPage: () -> Unit,
    onGenerate: suspend (String) -> ByteArray,
    onSave: (ByteArray) -> Unit
) {
    var modelReady by remember { mutableStateOf(initialReady) }
    var modelId by remember { mutableStateOf(initialModelId) }
    var taesdId by remember { mutableStateOf(initialTaesdId) }
    var progress by remember { mutableStateOf(0f) }
    var status by remember {
        mutableStateOf(if (initialReady) "Модели уже установлены на телефоне." else "Нужно скачать модель и небольшой декодер.")
    }
    var prompt by remember {
        mutableStateOf("A charming stylized 3D animated fox character, full body, expressive face, handcrafted detailed textures, cinematic studio lighting, professional animated film render")
    }
    var generating by remember { mutableStateOf(false) }
    var bitmap by remember { mutableStateOf<androidx.compose.ui.graphics.ImageBitmap?>(null) }
    var png by remember { mutableStateOf<ByteArray?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(modelId, taesdId) {
        if (modelReady || (modelId <= 0L && taesdId <= 0L)) return@LaunchedEffect
        while (true) {
            val model = withContext(Dispatchers.IO) { queryDownload(modelId) }
            val taesd = withContext(Dispatchers.IO) { queryDownload(taesdId) }
            if (!model.found || !taesd.found) {
                status = "Загрузку не удалось найти. Нажми «Скачать модели» ещё раз."
                clearDownloadIds()
                modelId = -1L
                taesdId = -1L
                break
            }

            if (model.status == DownloadManager.STATUS_SUCCESSFUL && modelId > 0L &&
                !onModelDownloadCompleted()) {
                status = "Файл основной модели неполный. Нажми «Скачать модели» ещё раз."
                clearDownloadIds()
                modelId = -1L
                taesdId = -1L
                break
            }

            val totalDownloaded = model.downloaded + taesd.downloaded
            val totalSize = model.total + taesd.total
            if (totalSize > 0L) progress = (totalDownloaded.toFloat() / totalSize.toFloat()).coerceIn(0f, 1f)

            val failed = listOf(model, taesd).firstOrNull { it.status == DownloadManager.STATUS_FAILED }
            if (failed != null) {
                status = "Загрузка прервалась (код ${failed.reason}). Проверь Wi-Fi и попробуй снова."
                clearDownloadIds()
                modelId = -1L
                taesdId = -1L
                break
            }

            val done = model.status == DownloadManager.STATUS_SUCCESSFUL &&
                taesd.status == DownloadManager.STATUS_SUCCESSFUL
            if (done) {
                modelReady = validateDownloadedFiles()
                status = if (modelReady) {
                    "Файлы загружены и проверены. Теперь можно генерировать изображения без интернета."
                } else {
                    "Проверка файлов не пройдена. Нажми «Скачать модели» ещё раз."
                }
                clearDownloadIds()
                modelId = -1L
                taesdId = -1L
                break
            }

            status = "Загружаю модели по Wi-Fi: ${(totalDownloaded / 1_000_000)} МБ из ${(totalSize / 1_000_000)} МБ."
            delay(1000)
        }
    }

    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("FireMind Animation", color = Color.White, fontSize = 23.sp)
            Text("Локальная генерация изображений • DreamShaper 8 LCM", color = Color(0xFF48D9CB), fontSize = 13.sp)
            Text(
                "Основная модель занимает около 1,63 ГБ, декодер — около 4,9 МБ. После загрузки запросы обрабатываются на телефоне.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )

            if (!modelReady) {
                Button(
                    onClick = {
                        try {
                            val ids = startDownloads()
                            modelId = ids.first
                            taesdId = ids.second
                            status = "Загрузка началась. Разрешено только подключение по Wi-Fi."
                        } catch (error: Exception) {
                            status = "Не удалось начать загрузку: " + (error.message ?: "ошибка")
                        }
                    },
                    enabled = modelId <= 0L && taesdId <= 0L,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text("Скачать модели по Wi-Fi")
                }
                if (modelId > 0L || taesdId > 0L) {
                    LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                }
            } else {
                Text("Модель установлена на устройстве.", color = Color(0xFF48D9CB), fontSize = 12.sp)
            }

            Text(status, color = Color(0xFFADB8CA), fontSize = 12.sp)
            TextButton(onClick = onOpenModelPage) {
                Text("Открыть карточку модели и лицензию", color = Color(0xFF8A6CFF))
            }

            OutlinedTextField(
                value = prompt,
                onValueChange = { if (it.length <= 1200) prompt = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Опиши персонажа, фон или текстуру") },
                minLines = 4,
                maxLines = 7
            )
            Text(
                "Первая версия создаёт изображения 512×512 за 6 шагов. Английские запросы обычно лучше соответствуют модели.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )
            Button(
                onClick = {
                    val text = prompt.trim()
                    val blocked = Regex(
                        "(?i)\\b(porn|nude|naked|explicit sexual|self[- ]?harm|suicide|gore|dismember)\\b|эротик|порн|обнаж[её]н|самоповрежден|суицид"
                    ).containsMatchIn(text)
                    if (text.isNotEmpty() && !generating) {
                        if (blocked) {
                            status = "Этот тип запроса не поддерживается. Используй безопасные художественные темы."
                        } else {
                            generating = true
                            status = "Генерирую локально. На этом телефоне процесс может быть медленным."
                            scope.launch {
                                try {
                                    val bytes = onGenerate(text)
                                    png = bytes
                                    val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                                        ?: throw IllegalStateException("Не удалось открыть созданный PNG.")
                                    bitmap = decoded.asImageBitmap()
                                    status = "Готово. Изображение создано на устройстве."
                                } catch (error: Exception) {
                                    status = "Ошибка генерации: " + (error.message ?: "неизвестная ошибка")
                                } finally {
                                    generating = false
                                }
                            }
                        }
                    }
                },
                enabled = modelReady && prompt.isNotBlank() && !generating,
                modifier = Modifier.fillMaxWidth()
            ) {
                if (generating) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CircularProgressIndicator(modifier = Modifier.size(18.dp), color = Color.White, strokeWidth = 2.dp)
                        Text("Генерация…")
                    }
                } else {
                    Text("Создать изображение на телефоне")
                }
            }

            bitmap?.let {
                Image(
                    bitmap = it,
                    contentDescription = "Созданное изображение",
                    modifier = Modifier.fillMaxWidth().heightIn(max = 440.dp),
                    contentScale = ContentScale.Fit
                )
            }
            png?.let { bytes ->
                Button(onClick = { onSave(bytes) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Сохранить PNG на устройство")
                }
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}
