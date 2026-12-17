package com.firemind.app

import android.os.Bundle
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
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

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                FireMindScreen()
            }
        }
    }
}

@Composable
private fun FireMindScreen() {
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("firemind", 0) }
    var endpoint by remember { mutableStateOf(prefs.getString("endpoint", "") ?: "") }
    var apiKey by remember { mutableStateOf("") }
    var draftEndpoint by remember { mutableStateOf(endpoint) }
    var draftKey by remember { mutableStateOf("") }
    var showSettings by remember { mutableStateOf(false) }
    var showClearHistoryConfirm by remember { mutableStateOf(false) }
    var settingsError by remember { mutableStateOf("") }
    var input by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    val messages = remember {
        mutableStateListOf(
            ChatMessage(
                "assistant",
                "Привет! Я FireMind — искусственный интеллект на базе модели Fire 1. Чтобы ответить, приложение отправляет контекст чата на настроенный сервер. Оператор сервера технически может увидеть текст. Не отправляй личные или секретные данные. Настрой HTTPS-адрес сервера в ⚙."
            )
        )
    }

    LaunchedEffect(messages.size) {
        if (messages.isNotEmpty()) listState.animateScrollToItem(messages.lastIndex)
    }

    fun sendCurrentMessage() {
        val text = input.trim()
        if (text.isEmpty() || sending) return
        input = ""
        messages.add(ChatMessage("user", text))

        if (endpoint.isBlank()) {
            messages.add(ChatMessage("assistant", "Сервер пока не настроен. Открой ⚙ и укажи адрес работающего сервера FireMind."))
            return
        }

        sending = true
        scope.launch {
            try {
                val answer = withContext(Dispatchers.IO) {
                    requestFireOne(endpoint, apiKey, messages.toList())
                }
                messages.add(ChatMessage("assistant", answer))
            } catch (e: Exception) {
                val reason = e.message?.take(220) ?: "Неизвестная ошибка"
                messages.add(ChatMessage("assistant", "Не удалось получить ответ от Fire 1. Проверь адрес сервера и подключение.\n\nТехническая информация: $reason"))
            } finally {
                sending = false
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
                    if (endpoint.isNotBlank()) "Адрес сервера задан" else "Сервер не подключён",
                    color = Muted,
                    fontSize = 12.sp
                )
                Spacer(Modifier.weight(1f))
                Text("0.5B · GGUF", color = Accent, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
            }

            LazyColumn(
                modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 14.dp),
                state = listState,
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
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
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(Panel, RoundedCornerShape(22.dp))
                        .padding(start = 16.dp, end = 8.dp, top = 7.dp, bottom = 7.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    BasicTextField(
                        value = input,
                        onValueChange = { input = it },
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
                    "Это ИИ. Текст отправляется на выбранный сервер; его оператор может увидеть сообщения. Не отправляй личные и секретные данные.",
                    modifier = Modifier.align(Alignment.CenterHorizontally).padding(top = 8.dp),
                    color = Muted,
                    fontSize = 10.sp
                )
            }
        }
    }

    if (showSettings) {
        AlertDialog(
            onDismissRequest = { showSettings = false },
            containerColor = Panel,
            title = { Text("Подключение Fire 1", color = MainText, fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Адрес работающего API-сервера. Например: https://firemind.example", color = Muted, fontSize = 12.sp)
                    OutlinedTextField(
                        value = draftEndpoint,
                        onValueChange = { draftEndpoint = it },
                        label = { Text("URL сервера") },
                        singleLine = true
                    )
                    OutlinedTextField(
                        value = draftKey,
                        onValueChange = { draftKey = it },
                        label = { Text("API-ключ (если требуется)") },
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation()
                    )
                    Text("Ключ хранится только в памяти приложения и пропадёт после его закрытия.", color = Muted, fontSize = 11.sp)
                    Text("Передача разрешена только по HTTPS. Сейчас публичный сервер FireMind закрыт до завершения проверок безопасности и права.", color = Muted, fontSize = 11.sp)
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
            text = { Text("Все сообщения текущего сеанса будут удалены из памяти приложения. На сервере история чата не хранится самим FireMind API, но журналы хостинга нужно проверять отдельно.", color = Muted) },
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

private fun requestFireOne(
    endpoint: String,
    apiKey: String,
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
        if (apiKey.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer $apiKey")

        val payload = JSONObject()
            .put("model", "fire-1")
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
