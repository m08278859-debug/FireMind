package com.firemind.app

import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.Locale
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

private const val MOTION_MODEL_FILE = "SprongMotion-14M-v1.0-Q8_0.gguf"
private const val MOTION_MODEL_SIZE = 33_337_824L
private const val MOTION_MODEL_SHA256 = "68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d"
private const val MOTION_MODEL_URL =
    "https://huggingface.co/SegerEnd/SprongMotion-14M/resolve/main/SprongMotion-14M-v1.0-Q8_0.gguf?download=true"
private const val MOTION_MODEL_PAGE = "https://huggingface.co/SegerEnd/SprongMotion-14M"
private const val MOTION_DOWNLOAD_ID_KEY = "firemotion_sprongmotion_download_id"

private val MOTION_JOINT_NAMES = arrayOf(
    "pelvis", "l_hip", "r_hip", "spine1", "l_knee", "r_knee", "spine2",
    "l_ankle", "r_ankle", "spine3", "l_foot", "r_foot", "neck", "l_collar",
    "r_collar", "head", "l_shoulder", "r_shoulder", "l_elbow", "r_elbow",
    "l_wrist", "r_wrist"
)

private data class MotionDownloadSnapshot(
    val found: Boolean,
    val status: Int = DownloadManager.STATUS_FAILED,
    val downloaded: Long = 0L,
    val total: Long = -1L,
    val reason: Int = 0
)

private data class GeneratedMotion(
    val frameCount: Int,
    val fps: Int,
    val jointCount: Int,
    val parents: IntArray,
    val restOffsets: FloatArray,
    val transforms: FloatArray,
    val bvhText: String
) {
    val durationSeconds: Float
        get() = frameCount.toFloat() / fps.toFloat()

    fun position(frame: Int, joint: Int, axis: Int): Float =
        transforms[(frame * jointCount + joint) * 7 + axis]

    fun rotation(frame: Int, joint: Int, axis: Int): Float =
        transforms[(frame * jointCount + joint) * 7 + 3 + axis]
}

class MotionGenerationActivity : ComponentActivity() {
    private lateinit var modelFile: File
    private var pendingText: String? = null
    private var pendingBvh: ByteArray? = null

    private val saveBvh = registerForActivityResult(
        ActivityResultContracts.CreateDocument("application/octet-stream")
    ) { uri -> writePending(uri, pendingBvh).also { pendingBvh = null } }

    private val saveBedrock = registerForActivityResult(
        ActivityResultContracts.CreateDocument("application/json")
    ) { uri -> writePending(uri, pendingText?.toByteArray(Charsets.UTF_8)).also { pendingText = null } }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val directory = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir
        directory.mkdirs()
        modelFile = File(directory, MOTION_MODEL_FILE)

        val prefs = getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
        val savedId = prefs.getLong(MOTION_DOWNLOAD_ID_KEY, -1L)
        val ready = isMotionModelValid()

        setContent {
            MaterialTheme {
                MotionGenerationScreen(
                    initialReady = ready,
                    initialDownloadId = savedId,
                    queryDownload = ::queryDownload,
                    startDownload = ::startDownload,
                    clearDownloadId = {
                        prefs.edit().remove(MOTION_DOWNLOAD_ID_KEY).apply()
                    },
                    validateModel = ::isMotionModelValid,
                    onOpenModelPage = {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(MOTION_MODEL_PAGE)))
                    },
                    onGenerate = ::generateMotion,
                    onSaveBvh = ::saveGeneratedBvh,
                    onSaveBedrock = ::saveGeneratedBedrock,
                    onOpenBlockbench = ::openInBlockbench
                )
            }
        }
    }

    private fun isMotionModelValid(): Boolean {
        if (!modelFile.isFile || modelFile.length() != MOTION_MODEL_SIZE) return false
        return try {
            val digest = MessageDigest.getInstance("SHA-256")
            modelFile.inputStream().buffered().use { input ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    digest.update(buffer, 0, count)
                }
            }
            digest.digest().joinToString("") { "%02x".format(it.toInt() and 0xFF) } == MOTION_MODEL_SHA256
        } catch (_: Exception) {
            false
        }
    }

    private fun startDownload(): Long {
        if (modelFile.exists() && !isMotionModelValid()) modelFile.delete()
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val request = DownloadManager.Request(Uri.parse(MOTION_MODEL_URL))
            .setTitle("FireMind — FireMotion movement model")
            .setDescription("33.3 MB. Downloaded once over Wi-Fi; generation then runs offline.")
            .setAllowedNetworkTypes(DownloadManager.Request.NETWORK_WIFI)
            .setAllowedOverRoaming(false)
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, MOTION_MODEL_FILE)
        val id = manager.enqueue(request)
        getSharedPreferences("firemind-animation", Context.MODE_PRIVATE)
            .edit().putLong(MOTION_DOWNLOAD_ID_KEY, id).apply()
        return id
    }

    private fun queryDownload(id: Long): MotionDownloadSnapshot {
        val cursor = (getSystemService(DOWNLOAD_SERVICE) as DownloadManager)
            .query(DownloadManager.Query().setFilterById(id)) ?: return MotionDownloadSnapshot(false)
        cursor.use {
            if (!it.moveToFirst()) return MotionDownloadSnapshot(false)
            return MotionDownloadSnapshot(
                found = true,
                status = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)),
                downloaded = it.getLong(it.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)),
                total = it.getLong(it.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)),
                reason = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON))
            )
        }
    }

    private suspend fun generateMotion(
        prompt: String,
        seconds: Float,
        loop: Boolean
    ): GeneratedMotion = withContext(Dispatchers.IO) {
        require(isMotionModelValid()) {
            "Сначала скачай и проверь отдельную модель FireMotion."
        }
        val raw = LocalMotionGenerator.generate(
            modelFile.absolutePath,
            prompt,
            seconds.coerceIn(0.5f, 10.0f),
            (System.nanoTime() and 0x7fffffff).toInt(),
            loop,
            Runtime.getRuntime().availableProcessors().coerceIn(2, 4)
        )
        decodeMotion(raw)
    }

    private fun decodeMotion(raw: ByteArray): GeneratedMotion {
        val buffer = ByteBuffer.wrap(raw).order(ByteOrder.nativeOrder())
        require(buffer.remaining() >= 16) { "Движок вернул слишком короткий результат." }
        val frames = buffer.int
        val fps = buffer.int
        val joints = buffer.int
        val bvhLength = buffer.int
        require(frames in 1..200 && fps == 20 && joints == 22 && bvhLength > 0) {
            "Неподдерживаемый формат результата модели."
        }
        val transformFloats = frames * joints * 7
        val requiredBytes = joints * 4 + joints * 3 * 4 + transformFloats * 4 + bvhLength
        require(buffer.remaining() == requiredBytes) { "Размер результата не совпадает с заголовком." }

        val parents = IntArray(joints) { buffer.int }
        val restOffsets = FloatArray(joints * 3) { buffer.float }
        val transforms = FloatArray(transformFloats) { buffer.float }
        val bvhBytes = ByteArray(bvhLength)
        buffer.get(bvhBytes)
        val bvh = bvhBytes.toString(Charsets.UTF_8)
        require(bvh.startsWith("HIERARCHY")) { "Не удалось проверить BVH-анимацию." }
        return GeneratedMotion(frames, fps, joints, parents, restOffsets, transforms, bvh)
    }

    private fun saveGeneratedBvh(motion: GeneratedMotion) {
        pendingBvh = motion.bvhText.toByteArray(Charsets.UTF_8)
        saveBvh.launch("FireMotion-${System.currentTimeMillis()}.bvh")
    }

    private fun saveGeneratedBedrock(motion: GeneratedMotion, loop: Boolean) {
        pendingText = createBedrockAnimation(motion, loop)
        saveBedrock.launch("FireMotion.animation.json")
    }

    private fun openInBlockbench(motion: GeneratedMotion, loop: Boolean) {
        val animationJson = createBedrockAnimation(motion, loop)
        val skeletonJson = JSONObject().apply {
            put("names", JSONArray(MOTION_JOINT_NAMES.toList()))
            put("parents", JSONArray().apply { motion.parents.forEach { put(it) } })
            put("restOffsets", JSONArray().apply { motion.restOffsets.forEach { put(it.toDouble()) } })
        }.toString()
        startActivity(
            Intent(this, AnimationActivity::class.java)
                .putExtra(AnimationActivity.EXTRA_BEDROCK_ANIMATION_JSON, animationJson)
                .putExtra(AnimationActivity.EXTRA_MOTION_SKELETON_JSON, skeletonJson)
        )
    }

    private fun writePending(uri: Uri?, bytes: ByteArray?) {
        if (uri == null || bytes == null) return
        try {
            contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                ?: throw IllegalStateException("Не удалось открыть выбранное место.")
            android.widget.Toast.makeText(this, "Файл сохранён.", android.widget.Toast.LENGTH_SHORT).show()
        } catch (error: Exception) {
            android.widget.Toast.makeText(
                this,
                "Ошибка сохранения: " + (error.message ?: "неизвестная ошибка"),
                android.widget.Toast.LENGTH_LONG
            ).show()
        }
    }

    override fun onDestroy() {
        pendingBvh = null
        pendingText = null
        super.onDestroy()
    }
}

private fun createBedrockAnimation(motion: GeneratedMotion, loop: Boolean): String {
    val bones = JSONObject()
    val frameStep = 2 // 10 keyframes per second; BVH retains the full 20 fps data.
    for (joint in 0 until motion.jointCount) {
        val rotationKeys = JSONObject()
        val positionKeys = JSONObject()
        val frames = (0 until motion.frameCount step frameStep).toMutableList()
        if (frames.lastOrNull() != motion.frameCount - 1) frames.add(motion.frameCount - 1)

        for (frame in frames) {
            val qx = motion.rotation(frame, joint, 0).toDouble()
            val qy = motion.rotation(frame, joint, 1).toDouble()
            val qz = motion.rotation(frame, joint, 2).toDouble()
            val qw = motion.rotation(frame, joint, 3).toDouble()
            val r20 = 2.0 * (qx * qz - qy * qw)
            val a = atan2(2.0 * (qx * qy + qz * qw), 1.0 - 2.0 * (qy * qy + qz * qz))
            val b = asin((-r20).coerceIn(-1.0, 1.0))
            val c = atan2(2.0 * (qy * qz + qx * qw), 1.0 - 2.0 * (qx * qx + qy * qy))
            // Bedrock animation import flips X and Y; reverse those signs before saving.
            val rotation = JSONArray()
                .put(-Math.toDegrees(c))
                .put(-Math.toDegrees(b))
                .put(Math.toDegrees(a))
            val time = String.format(Locale.US, "%.3f", frame.toFloat() / motion.fps.toFloat())
            rotationKeys.put(time, rotation)

            if (joint == 0) {
                val x0 = motion.position(0, 0, 0)
                val y0 = motion.position(0, 0, 1)
                val z0 = motion.position(0, 0, 2)
                val x = motion.position(frame, 0, 0) - x0
                val y = motion.position(frame, 0, 1) - y0
                val z = motion.position(frame, 0, 2) - z0
                positionKeys.put(
                    time,
                    JSONArray().put(-x * 16.0).put(y * 16.0).put(z * 16.0)
                )
            }
        }

        val bone = JSONObject().put("rotation", rotationKeys)
        if (joint == 0) bone.put("position", positionKeys)
        bones.put(MOTION_JOINT_NAMES[joint], bone)
    }

    val animation = JSONObject()
        .put("animation_length", motion.durationSeconds.toDouble())
        .put("loop", loop)
        .put("bones", bones)
    val animations = JSONObject().put("animation.firemind.generated", animation)
    return JSONObject()
        .put("format_version", "1.8.0")
        .put("animations", animations)
        .toString(2)
}

@Composable
private fun MotionGenerationScreen(
    initialReady: Boolean,
    initialDownloadId: Long,
    queryDownload: (Long) -> MotionDownloadSnapshot,
    startDownload: () -> Long,
    clearDownloadId: () -> Unit,
    validateModel: () -> Boolean,
    onOpenModelPage: () -> Unit,
    onGenerate: suspend (String, Float, Boolean) -> GeneratedMotion,
    onSaveBvh: (GeneratedMotion) -> Unit,
    onSaveBedrock: (GeneratedMotion, Boolean) -> Unit,
    onOpenBlockbench: (GeneratedMotion, Boolean) -> Unit
) {
    var modelReady by remember { mutableStateOf(initialReady) }
    var downloadId by remember { mutableStateOf(initialDownloadId) }
    var progress by remember { mutableFloatStateOf(0f) }
    var status by remember {
        mutableStateOf(if (initialReady) "Модель FireMotion установлена и проверена." else "Модель движения ещё не загружена.")
    }
    var prompt by remember { mutableStateOf("a person walks forward and waves with the right hand") }
    var seconds by remember { mutableFloatStateOf(4.0f) }
    var loop by remember { mutableStateOf(false) }
    var generating by remember { mutableStateOf(false) }
    var motion by remember { mutableStateOf<GeneratedMotion?>(null) }
    var currentFrame by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(downloadId) {
        if (downloadId <= 0L || modelReady) return@LaunchedEffect
        while (true) {
            val snapshot = withContext(Dispatchers.IO) { queryDownload(downloadId) }
            if (!snapshot.found) {
                status = "Загрузку не удалось найти. Запусти её снова."
                downloadId = -1L
                clearDownloadId()
                break
            }
            if (snapshot.total > 0L) {
                progress = (snapshot.downloaded.toFloat() / snapshot.total.toFloat()).coerceIn(0f, 1f)
            }
            when (snapshot.status) {
                DownloadManager.STATUS_SUCCESSFUL -> {
                    val valid = withContext(Dispatchers.IO) { validateModel() }
                    modelReady = valid
                    status = if (valid) {
                        "Файл модели загружен и контрольная сумма совпала. Теперь можно работать офлайн."
                    } else {
                        "Файл модели не прошёл проверку SHA-256. Удали загрузку и повтори её."
                    }
                    downloadId = -1L
                    clearDownloadId()
                    break
                }
                DownloadManager.STATUS_FAILED -> {
                    status = "Загрузка прервалась (код ${snapshot.reason}). Повтори попытку по Wi-Fi."
                    downloadId = -1L
                    clearDownloadId()
                    break
                }
            }
            status = "Загружаю отдельную модель FireMotion: ${(snapshot.downloaded / 1_000_000)} / 33 МБ"
            delay(1000)
        }
    }

    LaunchedEffect(motion) {
        val generated = motion ?: return@LaunchedEffect
        currentFrame = 0
        while (true) {
            delay((1000L / generated.fps).coerceAtLeast(1L))
            currentFrame = (currentFrame + 1) % generated.frameCount
        }
    }

    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("FIREMIND • ОТДЕЛЬНАЯ МОДЕЛЬ", color = Color(0xFF48D9CB), fontSize = 11.sp)
            Text("FireMotion", color = Color.White, fontSize = 25.sp)
            Text("SprongMotion-14M • локальная генерация движений", color = Color(0xFFADB8CA), fontSize = 13.sp)
            Text(
                "33,3 МБ • 22 сустава • 20 кадров/с • клипы 0,5–10 секунд. Модель создаёт движение человеческого скелета, а не готовые персонажи или видеоролики.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )

            if (!modelReady) {
                Button(
                    onClick = {
                        try {
                            downloadId = startDownload()
                            status = "Загрузка началась. Используется Wi-Fi."
                        } catch (error: Exception) {
                            status = "Не удалось начать загрузку: " + (error.message ?: "ошибка")
                        }
                    },
                    enabled = downloadId <= 0L,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(if (downloadId > 0L) "Модель загружается…" else "Скачать отдельную модель (33,3 МБ)")
                }
                if (downloadId > 0L) {
                    LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                }
            } else {
                Text("Модель установлена. После загрузки работает без интернета.", color = Color(0xFF48D9CB), fontSize = 12.sp)
            }
            Text(status, color = Color(0xFFADB8CA), fontSize = 12.sp)
            TextButton(onClick = onOpenModelPage) {
                Text("Модель, исходный код и лицензия Apache-2.0", color = Color(0xFF8A6CFF))
            }

            Text("Примеры движений", color = Color.White, fontSize = 13.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(onClick = { prompt = "a person walks forward naturally" }) { Text("Ходьба") }
                TextButton(onClick = { prompt = "a person waves with the right hand" }) { Text("Жест") }
                TextButton(onClick = { prompt = "a person jumps in place and lands softly" }) { Text("Прыжок") }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(onClick = { prompt = "a person turns around and walks away" }) { Text("Поворот") }
                TextButton(onClick = { prompt = "a person dances a simple upbeat sequence" }) { Text("Танец") }
                TextButton(onClick = { prompt = "a person sits down and stands up" }) { Text("Сесть") }
            }

            OutlinedTextField(
                value = prompt,
                onValueChange = { if (it.length <= 500) prompt = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Опиши движение на английском") },
                minLines = 2,
                maxLines = 4
            )
            Text("Сейчас модель лучше понимает английские описания обычных движений.", color = Color(0xFFADB8CA), fontSize = 11.sp)

            Text("Длительность: ${String.format(Locale.US, "%.1f", seconds)} сек", color = Color.White, fontSize = 13.sp)
            Slider(
                value = seconds,
                onValueChange = { seconds = it },
                valueRange = 0.5f..10.0f,
                steps = 18,
                enabled = !generating
            )
            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Checkbox(checked = loop, onCheckedChange = { loop = it }, enabled = !generating)
                Text("Сделать зацикленное движение", color = Color.White, fontSize = 12.sp)
            }

            Button(
                onClick = {
                    val text = prompt.trim()
                    val unsafeMotion = Regex(
                        "(?i)\\b(weapon|gun|knife|shoot|stab|attack|punch|kick|fight|assault)\\b|оруж|стрел|удар|нож|драк|напад"
                    ).containsMatchIn(text)
                    if (unsafeMotion) {
                        status = "В этой версии доступны обычные и спортивные движения, жесты и танцы."
                    } else if (text.isNotEmpty() && !generating) {
                        generating = true
                        status = "Генерирую движение на телефоне. Это может занять некоторое время."
                        scope.launch {
                            try {
                                motion = onGenerate(text, seconds, loop)
                                status = "Готово: ${motion?.frameCount} кадров, ${motion?.fps} кадров/с. BVH можно открыть в совместимом 3D-редакторе."
                            } catch (error: Exception) {
                                status = "Ошибка генерации: " + (error.message ?: "неизвестная ошибка")
                            } finally {
                                generating = false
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
                        Text("Создаю движение…")
                    }
                } else {
                    Text("Создать анимацию на телефоне")
                }
            }

            motion?.let { generated ->
                Text("Предпросмотр скелетного движения", color = Color.White, fontSize = 15.sp)
                MotionPreviewCanvas(generated, currentFrame)
                Text(
                    "Кадр ${currentFrame + 1} из ${generated.frameCount} • ${generated.fps} FPS",
                    color = Color(0xFFADB8CA), fontSize = 11.sp
                )
                Button(onClick = { onSaveBvh(generated) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Сохранить BVH (полные 20 FPS)")
                }
                OutlinedButton(
                    onClick = { onSaveBedrock(generated, loop) },
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text("Сохранить анимацию для Blockbench")
                }
                OutlinedButton(
                    onClick = { onOpenBlockbench(generated, loop) },
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text("Открыть и импортировать в Blockbench")
                }
            }

            Text(
                "FireMotion — отдельная модель, она не заменяет Fire 1 и не использует облако. SprongMotion создаёт человеческий скелет без пальцев; для анимации в Blockbench нужен скелет/манекен с соответствующими костями. Качество движений может различаться от запроса к запросу.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )
            Spacer(Modifier.height(8.dp))
        }
    }
}

@Composable
private fun MotionPreviewCanvas(motion: GeneratedMotion, frame: Int) {
    val bounds = remember(motion) {
        var minX = Float.POSITIVE_INFINITY
        var maxX = Float.NEGATIVE_INFINITY
        var minY = Float.POSITIVE_INFINITY
        var maxY = Float.NEGATIVE_INFINITY
        for (f in 0 until motion.frameCount) {
            for (j in 0 until motion.jointCount) {
                minX = min(minX, motion.position(f, j, 0))
                maxX = max(maxX, motion.position(f, j, 0))
                minY = min(minY, motion.position(f, j, 1))
                maxY = max(maxY, motion.position(f, j, 1))
            }
        }
        floatArrayOf(minX, maxX, minY, maxY)
    }

    Canvas(
        modifier = Modifier
            .fillMaxWidth()
            .height(250.dp)
            .background(Color(0xFF101A29), RoundedCornerShape(18.dp))
    ) {
        val spanX = (bounds[1] - bounds[0]).coerceAtLeast(0.45f)
        val spanY = (bounds[3] - bounds[2]).coerceAtLeast(0.8f)
        val scale = min(size.width * 0.78f / spanX, size.height * 0.84f / spanY)
        val centerX = size.width / 2f
        val centerY = size.height / 2f
        val x0 = (bounds[0] + bounds[1]) / 2f
        val y0 = (bounds[2] + bounds[3]) / 2f
        val points = Array(motion.jointCount) { joint ->
            val x = motion.position(frame.coerceIn(0, motion.frameCount - 1), joint, 0)
            val y = motion.position(frame.coerceIn(0, motion.frameCount - 1), joint, 1)
            Offset(centerX + (x - x0) * scale, centerY - (y - y0) * scale)
        }
        for (joint in 0 until motion.jointCount) {
            val parent = motion.parents[joint]
            if (parent >= 0 && parent < motion.jointCount) {
                drawLine(
                    color = Color(0xFF4CD9D2),
                    start = points[parent],
                    end = points[joint],
                    strokeWidth = 5.dp.toPx(),
                    cap = StrokeCap.Round
                )
            }
        }
        points.forEachIndexed { index, point ->
            drawCircle(
                color = if (index == 0 || index == 15) Color(0xFFFFC56E) else Color(0xFFF0F4FA),
                radius = if (index == 0 || index == 15) 5.dp.toPx() else 3.5.dp.toPx(),
                center = point
            )
        }
    }
}
