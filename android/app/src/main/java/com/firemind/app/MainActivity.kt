package com.firemind.app

import android.content.Intent
import android.os.Bundle
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Base64
import android.widget.VideoView
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Send
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Divider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val Bg = Color(0xFF090D16)
private val Panel = Color(0xFF121A2A)
private val Panel2 = Color(0xFF1A2437)
private val Accent = Color(0xFF8A6CFF)
private val Cyan = Color(0xFF48D9CB)
private val MainText = Color(0xFFF3F5FC)
private val Muted = Color(0xFF929DB2)

private data class ChatMessage(val role: String, val content: String)
private data class ModelOption(val id: String, val name: String, val provider: String)
private data class GeneratedMedia(val mimeType: String, val bytes: ByteArray)

private const val MAX_CHAT_MESSAGE_CHARS = 8_000
private const val MAX_CHAT_HISTORY_MESSAGES = 40
private const val MAX_CHAT_HISTORY_CHARS = 10_000

/**
 * Tiny bounded client-side preparation only: retain the newest conversation context
 * within strict limits before creating the HTTPS request. This is not AI inference.
 */
private fun buildBoundedChatHistory(history: List<ChatMessage>): List<ChatMessage> {
    val newestFirst = ArrayList<ChatMessage>(MAX_CHAT_HISTORY_MESSAGES)
    var totalChars = 0

    for (message in history.asReversed()) {
        if (newestFirst.size >= MAX_CHAT_HISTORY_MESSAGES) break
        val remaining = MAX_CHAT_HISTORY_CHARS - totalChars
        if (remaining <= 0) break

        val boundedContent = if (message.content.length > remaining) {
            message.content.takeLast(remaining)
        } else {
            message.content
        }
        if (boundedContent.isNotEmpty()) {
            newestFirst.add(ChatMessage(message.role, boundedContent))
            totalChars += boundedContent.length
        }
        if (boundedContent.length < message.content.length) break
    }

    return newestFirst.asReversed()
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                FireMindScreen()
            }
        }
    }

    override fun onDestroy() {
        cacheDir.resolve("firemind-preview.mp4").delete()
        super.onDestroy()
    }
}

@Composable
private fun FireMindScreen() {
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("firemind", 0) }
    val installId = remember {
        (prefs.getString("install_id", null) ?: UUID.randomUUID().toString()).also {
            prefs.edit().putString("install_id", it).apply()
        }
    }
    var endpoint by remember { mutableStateOf(prefs.getString("endpoint", "") ?: "") }
    var apiKey by remember { mutableStateOf("") }
    var draftEndpoint by remember { mutableStateOf(endpoint) }
    var draftKey by remember { mutableStateOf("") }
    var showSettings by remember { mutableStateOf(false) }
    var showClearHistoryConfirm by remember { mutableStateOf(false) }
    var settingsError by remember { mutableStateOf("") }
    var input by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    var selectedModel by remember { mutableStateOf(prefs.getString("model", "fire-1-cloud") ?: "fire-1-cloud") }
    var availableModels by remember { mutableStateOf(listOf(ModelOption("fire-1-cloud", "Fire 1 Cloud · Gemma 4", "Cloudflare Workers AI"))) }
    var modelStatus by remember { mutableStateOf("Список моделей ещё не загружен") }
    var usageSummary by remember { mutableStateOf("Квота Cloudflare появится после подключения Worker") }
    var usageRefreshTick by remember { mutableStateOf(0) }
    var modelRefreshTick by remember { mutableStateOf(0) }
    var showModelsDialog by remember { mutableStateOf(false) }
    var showGenerationDialog by remember { mutableStateOf(false) }
    var generationKind by remember { mutableStateOf("image") }
    var generationPrompt by remember { mutableStateOf("") }
    var generatingMedia by remember { mutableStateOf(false) }
    var mediaStatus by remember { mutableStateOf("") }
    var mediaPreviewImage by remember { mutableStateOf<ImageBitmap?>(null) }
    var mediaPreviewVideoFile by remember { mutableStateOf<File?>(null) }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    val messages = remember {
        mutableStateListOf(
            ChatMessage(
                "assistant",
                "Привет! Я FireMind. Ответы формируются облачной моделью: телефон не скачивает AI-модели и не выполняет их вычисления. Текст переписки отправляется в Cloudflare для обработки. Не отправляй личные и секретные данные. Настрой адрес Worker в ⚙."
            )
        )
    }

    LaunchedEffect(messages.size) {
        if (messages.isNotEmpty()) listState.animateScrollToItem(messages.lastIndex)
    }

    LaunchedEffect(endpoint, apiKey, modelRefreshTick) {
        if (endpoint.isBlank()) {
            modelStatus = "Сначала укажи адрес Cloudflare Worker"
        } else {
            modelStatus = "Загружаю каталог моделей…"
            try {
                val fetched = withContext(Dispatchers.IO) {
                    requestFireMindModels(endpoint, apiKey, installId)
                }
                if (fetched.isEmpty()) {
                    modelStatus = "Облачный каталог пока не опубликовал модели"
                } else {
                    availableModels = fetched
                    if (fetched.none { it.id == selectedModel }) {
                        selectedModel = fetched.first().id
                        prefs.edit().putString("model", selectedModel).apply()
                    }
                    modelStatus = "Доступно моделей: ${fetched.size}"
                }
            } catch (_: Exception) {
                modelStatus = "Не удалось загрузить каталог. Проверь URL Worker и ключ доступа."
            }
        }
    }

    LaunchedEffect(endpoint, apiKey, installId, usageRefreshTick) {
        if (endpoint.isBlank()) {
            usageSummary = "Подключи Cloudflare Worker, чтобы узнать условия бесплатной квоты"
        } else {
            try {
                usageSummary = withContext(Dispatchers.IO) {
                    requestFireMindUsage(endpoint, apiKey, installId)
                }
            } catch (_: Exception) {
                usageSummary = "Облачная квота недоступна: проверь Worker"
            }
        }
    }

    fun startMediaGeneration() {
        val prompt = generationPrompt.trim()
        if (prompt.isEmpty() || generatingMedia) return
        if (endpoint.isBlank()) {
            mediaStatus = "Сначала настрой HTTPS-адрес Cloudflare Worker в настройках."
            showGenerationDialog = false
            return
        }

        val kind = generationKind
        generationPrompt = ""
        showGenerationDialog = false
        generatingMedia = true
        mediaStatus = if (kind == "image") "Создаю изображение…" else "Создаю видео…"

        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    requestFireMindMedia(endpoint, apiKey, installId, kind, prompt)
                }
                if (kind == "image" && result.mimeType.startsWith("image/")) {
                    val bitmap = withContext(Dispatchers.IO) {
                        BitmapFactory.decodeByteArray(result.bytes, 0, result.bytes.size)?.asImageBitmap()
                            ?: throw IllegalStateException("Не удалось открыть изображение.")
                    }
                    mediaPreviewVideoFile?.delete()
                    mediaPreviewVideoFile = null
                    mediaPreviewImage = bitmap
                    mediaStatus = "Изображение создано."
                } else if (kind == "video" && result.mimeType == "video/mp4") {
                    val file = withContext(Dispatchers.IO) {
                        val target = File(context.cacheDir, "firemind-preview.mp4")
                        target.writeBytes(result.bytes)
                        target
                    }
                    mediaPreviewVideoFile = file
                    mediaPreviewImage = null
                    mediaStatus = "Видео создано. Оно временно хранится в кэше приложения."
                } else {
                    throw IllegalStateException("Сервер вернул неподдерживаемый тип медиа.")
                }
            } catch (e: Exception) {
                val reason = e.message?.take(180) ?: "Провайдер недоступен."
                mediaStatus = "Не удалось создать медиа: $reason"
            } finally {
                generatingMedia = false
                usageRefreshTick += 1
            }
        }
    }

    fun sendCurrentMessage() {
        val text = input.trim()
        if (text.isEmpty() || sending) return
        if (text.length > MAX_CHAT_MESSAGE_CHARS) {
            messages.add(ChatMessage("assistant", "Сообщение слишком длинное. Максимум — 8 000 символов."))
            return
        }
        input = ""
        messages.add(ChatMessage("user", text))

        if (endpoint.isBlank()) {
            messages.add(ChatMessage("assistant", "Облачный API ещё не настроен. Открой ⚙ и укажи адрес Cloudflare Worker."))
            return
        }

        sending = true
        // Only a small, bounded slice of history is prepared and sent to the cloud.
        val requestHistory = buildBoundedChatHistory(messages.toList())
        val modelForRequest = selectedModel
        scope.launch {
            try {
                val answer = withContext(Dispatchers.IO) {
                    requestFireOne(endpoint, apiKey, installId, modelForRequest, requestHistory)
                }
                messages.add(ChatMessage("assistant", answer))
            } catch (e: Exception) {
                val reason = e.message?.take(220) ?: "Неизвестная ошибка"
                messages.add(ChatMessage("assistant", "Не удалось получить ответ от Fire 1 Cloud. Проверь URL Worker и подключение.\n\nТехническая информация: $reason"))
            } finally {
                sending = false
                usageRefreshTick += 1
            }
        }
    }

    Surface(modifier = Modifier.fillMaxSize(), color = Bg) {
        Column(modifier = Modifier.fillMaxSize()) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(
                    modifier = Modifier
                        .size(42.dp)
                        .background(Brush.linearGradient(listOf(Accent, Cyan)), RoundedCornerShape(14.dp)),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(Icons.Outlined.AutoAwesome, contentDescription = null, tint = Color.White)
                }
                Spacer(Modifier.width(11.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text("FireMind", color = MainText, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                    Text("FIRE 1  •  AI CHAT", color = Muted, fontSize = 10.sp, letterSpacing = 1.5.sp)
                }
                TextButton(onClick = {
                    context.startActivity(
                        Intent(context, AnimationHubActivity::class.java)
                            .putExtra(FireMotionCloudActivity.EXTRA_ENDPOINT, endpoint)
                            .putExtra(FireMotionCloudActivity.EXTRA_API_KEY, apiKey)
                            .putExtra(FireMotionCloudActivity.EXTRA_INSTALL_ID, installId)
                    )
                }) {
                    Text("АНИМАЦИЯ", color = Cyan, fontSize = 10.sp, fontWeight = FontWeight.Bold)
                }
                IconButton(onClick = {
                    draftEndpoint = endpoint
                    draftKey = apiKey
                    showSettings = true
                }) {
                    Icon(Icons.Outlined.Settings, contentDescription = "Настройки", tint = MainText)
                }
            }

            Divider(color = Color(0xFF202A3A), thickness = 1.dp)

            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(Modifier.size(7.dp).background(if (endpoint.isNotBlank()) Cyan else Muted, CircleShape))
                Spacer(Modifier.width(8.dp))
                Text(
                    if (endpoint.isNotBlank()) "Облачный API подключён" else "Облачный API не подключён",
                    color = Muted,
                    fontSize = 12.sp
                )
                Spacer(Modifier.weight(1f))
                TextButton(onClick = { showModelsDialog = true }) {
                    Text("Модель: ${availableModels.firstOrNull { it.id == selectedModel }?.name ?: selectedModel}", color = Accent, fontSize = 11.sp)
                }
            }

            Text(
                usageSummary,
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
                color = Muted,
                fontSize = 9.sp,
                lineHeight = 12.sp
            )

            LazyColumn(
                modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp),
                state = listState,
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                if (mediaStatus.isNotBlank()) {
                    item {
                        Text(mediaStatus, color = Muted, fontSize = 12.sp, modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp))
                    }
                }
                mediaPreviewImage?.let { preview ->
                    item {
                        Image(
                            bitmap = preview,
                            contentDescription = "Созданное изображение FireMind",
                            modifier = Modifier.fillMaxWidth().heightIn(max = 320.dp),
                            contentScale = ContentScale.Fit
                        )
                    }
                }
                mediaPreviewVideoFile?.let { previewFile ->
                    item {
                        AndroidView(
                            factory = { viewContext ->
                                VideoView(viewContext).apply {
                                    setVideoURI(Uri.fromFile(previewFile))
                                    setOnCompletionListener { it.seekTo(0); it.start() }
                                    start()
                                }
                            },
                            modifier = Modifier.fillMaxWidth().height(220.dp)
                        )
                    }
                }
                itemsIndexed(messages) { _, message ->
                    MessageBubble(message)
                }
                if (sending) {
                    item {
                        Row(
                            modifier = Modifier.padding(start = 8.dp, bottom = 8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Box(Modifier.size(7.dp).background(Cyan, CircleShape))
                            Spacer(Modifier.width(9.dp))
                            Text("Fire 1 готовит ответ…", color = Muted, fontSize = 13.sp)
                        }
                    }
                }
            }

            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Bg)
                    .padding(horizontal = 12.dp, vertical = 12.dp)
            ) {
                Text(
                    "Телефон делает только лёгкую подготовку текста и HTTPS-запрос. В запрос отправляется не более 40 последних сообщений и 10 000 символов истории; AI-модель работает удалённо.",
                    modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
                    color = Muted,
                    fontSize = 10.sp
                )
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(Panel, RoundedCornerShape(22.dp))
                        .padding(start = 16.dp, end = 8.dp, top = 7.dp, bottom = 7.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    BasicTextField(
                        value = input,
                        onValueChange = { if (it.length <= MAX_CHAT_MESSAGE_CHARS) input = it },
                        modifier = Modifier.weight(1f).padding(vertical = 10.dp),
                        enabled = !sending,
                        textStyle = MaterialTheme.typography.bodyLarge.copy(color = MainText),
                        cursorBrush = Brush.verticalGradient(listOf(Accent, Cyan)),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { sendCurrentMessage() }),
                        decorationBox = { inner ->
                            Box {
                                if (input.isEmpty()) Text("Написать FireMind…", color = Muted, fontSize = 15.sp)
                                inner()
                            }
                        }
                    )
                    IconButton(
                        onClick = { sendCurrentMessage() },
                        enabled = input.isNotBlank() && !sending,
                        modifier = Modifier
                            .size(44.dp)
                            .background(
                                if (input.isNotBlank() && !sending) Accent else Panel2,
                                CircleShape
                            )
                    ) {
                        Icon(Icons.Outlined.Send, contentDescription = "Отправить", tint = Color.White)
                    }
                }
                Text(
                    "Это ИИ. Ответ формируется в облаке. Телефон не запускает AI-модель. Не отправляй личные и секретные данные.",
                    modifier = Modifier.align(Alignment.CenterHorizontally).padding(top = 8.dp),
                    color = Muted,
                    fontSize = 10.sp
                )
            }
        }
    }

    if (showGenerationDialog) {
        AlertDialog(
            onDismissRequest = { showGenerationDialog = false },
            containerColor = Panel,
            title = {
                Text(
                    if (generationKind == "image") "Создать изображение" else "Создать видео",
                    color = MainText,
                    fontWeight = FontWeight.Bold
                )
            },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        "Опиши, что нужно создать. Текст отправляется в облако Cloudflare для обработки; не добавляй личные данные.",
                        color = Muted,
                        fontSize = 12.sp
                    )
                    OutlinedTextField(
                        value = generationPrompt,
                        onValueChange = { if (it.length <= 3000) generationPrompt = it },
                        label = { Text("Описание") },
                        minLines = 3,
                        maxLines = 5
                    )
                    Text(
                        if (generationKind == "image") "Лимит: 59 изображений на установку приложения."
                        else "Лимит: 59 видео на установку приложения.",
                        color = Muted,
                        fontSize = 11.sp
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = { startMediaGeneration() },
                    enabled = generationPrompt.isNotBlank() && !generatingMedia,
                    colors = ButtonDefaults.buttonColors(containerColor = Accent)
                ) { Text("Создать") }
            },
            dismissButton = {
                TextButton(onClick = { showGenerationDialog = false }) {
                    Text("Отмена", color = Muted)
                }
            }
        )
    }

    if (showModelsDialog) {
        AlertDialog(
            onDismissRequest = { showModelsDialog = false },
            containerColor = Panel,
            title = { Text("Модели FireMind", color = MainText, fontWeight = FontWeight.Bold) },
            text = {
                Column(
                    modifier = Modifier.fillMaxWidth().heightIn(max = 340.dp).verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Text(modelStatus, color = Muted, fontSize = 12.sp)
                    availableModels.take(30).forEach { model ->
                        Row(
                            modifier = Modifier.fillMaxWidth().clickable {
                                selectedModel = model.id
                                prefs.edit().putString("model", selectedModel).apply()
                                showModelsDialog = false
                            }.padding(vertical = 5.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            RadioButton(
                                selected = selectedModel == model.id,
                                onClick = {
                                    selectedModel = model.id
                                    prefs.edit().putString("model", selectedModel).apply()
                                    showModelsDialog = false
                                }
                            )
                            Column(modifier = Modifier.weight(1f)) {
                                Text(model.name, color = MainText, fontSize = 14.sp)
                                Text("${model.provider} · ${model.id}", color = Muted, fontSize = 10.sp)
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { modelRefreshTick += 1 }) {
                    Text("Обновить список", color = Accent)
                }
            },
            dismissButton = {
                TextButton(onClick = { showModelsDialog = false }) {
                    Text("Закрыть", color = Muted)
                }
            }
        )
    }

    if (showSettings) {
        AlertDialog(
            onDismissRequest = { showSettings = false },
            containerColor = Panel,
            title = { Text("Подключение FireMind API", color = MainText, fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Адрес Cloudflare Worker. Например: https://firemind-cloud.example.workers.dev", color = Muted, fontSize = 12.sp)
                    OutlinedTextField(
                        value = draftEndpoint,
                        onValueChange = { draftEndpoint = it },
                        label = { Text("URL Cloudflare Worker") },
                        singleLine = true
                    )
                    OutlinedTextField(
                        value = draftKey,
                        onValueChange = { draftKey = it },
                        label = { Text("Ключ доступа Worker") },
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation()
                    )
                    Text("Введи секрет, созданный владельцем Worker. Он хранится только в памяти приложения и пропадёт после его закрытия.", color = Muted, fontSize = 11.sp)
                    Text("После сохранения приложение запросит облачный каталог по /v1/models. Не вставляй ключи провайдера или Cloudflare API в приложение.", color = Muted, fontSize = 11.sp)
                    if (settingsError.isNotBlank()) {
                        Text(settingsError, color = Color(0xFFFF8A8A), fontSize = 12.sp)
                    }
                    TextButton(
                        onClick = { showClearHistoryConfirm = true },
                        enabled = !sending
                    ) {
                        Text("Очистить локальную переписку", color = Color(0xFFFFA0A0))
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val candidate = draftEndpoint.trim().trimEnd('/')
                        val parsed = if (candidate.isBlank()) null else runCatching { URL(candidate) }.getOrNull()
                        if (candidate.isNotBlank() && (parsed == null || parsed.protocol != "https" || parsed.host.isNullOrBlank() || parsed.userInfo != null || parsed.query != null || parsed.ref != null)) {
                            settingsError = "Укажи корректный адрес вида https://example.com. Незашифрованный HTTP запрещён."
                            return@Button
                        }
                        endpoint = candidate
                        apiKey = draftKey.trim()
                        settingsError = ""
                        prefs.edit().putString("endpoint", endpoint).apply()
                        showSettings = false
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = Accent)
                ) { Text("Сохранить") }
            },
            dismissButton = {
                TextButton(onClick = { showSettings = false }) { Text("Отмена", color = Muted) }
            }
        )
    }

    if (showClearHistoryConfirm) {
        AlertDialog(
            onDismissRequest = { showClearHistoryConfirm = false },
            containerColor = Panel,
            title = { Text("Очистить переписку?", color = MainText, fontWeight = FontWeight.Bold) },
            text = { Text("Все сообщения текущего сеанса будут удалены из памяти приложения. FireMind не сохраняет переписку на своём сервере. Текст отправляется в Cloudflare для обработки; не отправляй личные данные.", color = Muted) },
            confirmButton = {
                Button(
                    onClick = {
                        messages.clear()
                        input = ""
                        messages.add(ChatMessage("assistant", "Локальная переписка очищена. Сообщения хранятся только в памяти текущего сеанса."))
                        showClearHistoryConfirm = false
                        showSettings = false
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = Accent)
                ) { Text("Очистить") }
            },
            dismissButton = {
                TextButton(onClick = { showClearHistoryConfirm = false }) {
                    Text("Отмена", color = Muted)
                }
            }
        )
    }
}

@Composable
private fun MessageBubble(message: ChatMessage) {
    val isUser = message.role == "user"
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth(0.88f)
                .background(
                    if (isUser) Color(0xFF29244A) else Panel,
                    RoundedCornerShape(
                        topStart = 18.dp,
                        topEnd = 18.dp,
                        bottomStart = if (isUser) 18.dp else 5.dp,
                        bottomEnd = if (isUser) 5.dp else 18.dp
                    )
                )
                .padding(horizontal = 15.dp, vertical = 12.dp)
        ) {
            Text(
                if (isUser) "Вы" else "FIREMIND",
                color = if (isUser) Color(0xFFB7A8FF) else Cyan,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 1.sp
            )
            Spacer(Modifier.height(5.dp))
            Text(message.content, color = MainText, fontSize = 14.sp, lineHeight = 21.sp)
        }
    }
}

private fun readLimitedBytes(input: java.io.InputStream, maxBytes: Int): ByteArray {
    val output = ByteArrayOutputStream()
    val buffer = ByteArray(8192)
    var total = 0
    while (true) {
        val count = input.read(buffer)
        if (count < 0) break
        total += count
        require(total <= maxBytes) { "Ответ сервера слишком большой." }
        output.write(buffer, 0, count)
    }
    return output.toByteArray()
}

private fun requestFireMindMedia(
    endpoint: String,
    apiKey: String,
    installId: String,
    kind: String,
    prompt: String
): GeneratedMedia {
    require(kind == "image" || kind == "video") { "Неизвестный тип генерации." }
    val baseUrl = URL(endpoint.trimEnd('/'))
    require(baseUrl.protocol == "https" && !baseUrl.host.isNullOrBlank() && baseUrl.userInfo == null && baseUrl.query == null && baseUrl.ref == null) {
        "Для защиты данных разрешены только корректные HTTPS-адреса."
    }
    val route = if (kind == "image") "image" else "video"
    val connection = (URL("${baseUrl.toString().trimEnd('/')}/v1/generations/$route").openConnection() as HttpURLConnection)
    try {
        connection.requestMethod = "POST"
        connection.connectTimeout = 20_000
        connection.readTimeout = if (kind == "image") 240_000 else 600_000
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json")
        connection.setRequestProperty("X-FireMind-Install-ID", installId)
        if (apiKey.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer $apiKey")

        val payload = JSONObject().put("prompt", prompt)
        connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val responseBytes = stream?.use {
            readLimitedBytes(it, if (code in 200..299) 32 * 1024 * 1024 else 96 * 1024)
        } ?: ByteArray(0)
        val responseText = responseBytes.toString(Charsets.UTF_8)
        if (code !in 200..299) {
            val detail = runCatching { JSONObject(responseText).optString("detail") }.getOrNull()
            throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "HTTP $code")
        }

        val response = JSONObject(responseText)
        val mimeType = response.getString("mime_type")
        val encoded = response.getString("content_base64")
        val decoded = Base64.decode(encoded, Base64.DEFAULT)
        val maxOutput = if (kind == "image") 12 * 1024 * 1024 else 22 * 1024 * 1024
        require(decoded.isNotEmpty() && decoded.size <= maxOutput) { "Полученный файл пустой или слишком большой." }
        val expectedMime = if (kind == "image") setOf("image/png", "image/jpeg") else setOf("video/mp4")
        require(mimeType in expectedMime) { "Сервер вернул неожиданный формат файла." }
        return GeneratedMedia(mimeType, decoded)
    } finally {
        connection.disconnect()
    }
}

private fun requestFireMindUsage(endpoint: String, apiKey: String, installId: String): String {
    val baseUrl = URL(endpoint.trimEnd('/'))
    require(baseUrl.protocol == "https" && !baseUrl.host.isNullOrBlank() && baseUrl.userInfo == null && baseUrl.query == null && baseUrl.ref == null) {
        "Для защиты переписки разрешены только корректные HTTPS-адреса."
    }
    val connection = (URL("${baseUrl.toString().trimEnd('/')}/v1/usage").openConnection() as HttpURLConnection)
    try {
        connection.requestMethod = "GET"
        connection.connectTimeout = 12_000
        connection.readTimeout = 12_000
        connection.setRequestProperty("X-FireMind-Install-ID", installId)
        if (apiKey.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer $apiKey")
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val responseText = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (code !in 200..299) {
            val detail = runCatching { JSONObject(responseText).optString("detail") }.getOrNull()
            throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "HTTP $code")
        }
        val usageResponse = JSONObject(responseText)
        if (usageResponse.optString("provider") == "cloudflare-workers-ai") {
            return usageResponse.optString("notice", "Облачная квота общая для аккаунта Cloudflare.")
        }
        val root = usageResponse.getJSONObject("features")
        fun remaining(feature: String): String {
            val data = root.getJSONObject(feature)
            val state = if (data.optBoolean("enabled")) "доступно" else "не настроено"
            return "${data.getInt("remaining")}/${data.getInt("limit")} ($state)"
        }
        return "Остаток: глубокое мышление ${remaining("deep_reasoning")} · изображения ${remaining("image_generation")} · видео ${remaining("video_generation")} · анимация ${remaining("animation_generation")}"
    } finally {
        connection.disconnect()
    }
}

private fun requestFireMindModels(endpoint: String, apiKey: String, installId: String): List<ModelOption> {
    val baseUrl = URL(endpoint.trimEnd('/'))
    require(baseUrl.protocol == "https" && !baseUrl.host.isNullOrBlank() && baseUrl.userInfo == null && baseUrl.query == null && baseUrl.ref == null) {
        "Для защиты переписки разрешены только корректные HTTPS-адреса."
    }
    val connection = (URL("${baseUrl.toString().trimEnd('/')}/v1/models").openConnection() as HttpURLConnection)
    try {
        connection.requestMethod = "GET"
        connection.connectTimeout = 12_000
        connection.readTimeout = 12_000
        connection.setRequestProperty("X-FireMind-Install-ID", installId)
        if (apiKey.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer $apiKey")
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val responseText = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (code !in 200..299) {
            val detail = runCatching { JSONObject(responseText).optString("detail") }.getOrNull()
            throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "HTTP $code")
        }
        val data = JSONObject(responseText).getJSONArray("data")
        return (0 until data.length()).map { index ->
            val item = data.getJSONObject(index)
            val id = item.getString("id")
            ModelOption(
                id = id,
                name = item.optString("display_name", id).ifBlank { id },
                provider = item.optString("provider", "unknown")
            )
        }
    } finally {
        connection.disconnect()
    }
}

private fun requestFireOne(
    endpoint: String,
    apiKey: String,
    installId: String,
    modelId: String,
    history: List<ChatMessage>
): String {
    val baseUrl = URL(endpoint.trimEnd('/'))
    require(baseUrl.protocol == "https" && !baseUrl.host.isNullOrBlank() && baseUrl.userInfo == null && baseUrl.query == null && baseUrl.ref == null) {
        "Для защиты переписки разрешены только корректные HTTPS-адреса."
    }
    val connection = (URL("${baseUrl.toString().trimEnd('/')}/v1/chat/completions").openConnection() as HttpURLConnection)
    try {
        connection.requestMethod = "POST"
        connection.connectTimeout = 20_000
        connection.readTimeout = 180_000
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json")
        connection.setRequestProperty("X-FireMind-Install-ID", installId)
        if (apiKey.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer $apiKey")

        val payload = JSONObject()
            .put("model", modelId)
            .put("messages", JSONArray().apply {
                history.takeLast(40).forEach { message ->
                    put(JSONObject().put("role", message.role).put("content", message.content))
                }
            })
            .put("max_tokens", 512)
            .put("temperature", 0.7)

        connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val responseText = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (code !in 200..299) {
            val detail = runCatching { JSONObject(responseText).optString("detail") }.getOrNull()
            throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "HTTP $code")
        }

        val response = JSONObject(responseText)
        return response.getJSONArray("choices")
            .getJSONObject(0)
            .getJSONObject("message")
            .getString("content")
            .trim()
            .ifBlank { "Модель вернула пустой ответ." }
    } finally {
        connection.disconnect()
    }
}
