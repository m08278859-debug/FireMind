package com.firemind.app

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

class AnimationHubActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                AnimationHubScreen {
                    startActivity(Intent(this, AnimationActivity::class.java))
                }
            }
        }
    }
}

@Composable
private fun AnimationHubScreen(onOpenBlockbench: () -> Unit) {
    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Text("FIREMIND • CREATIVE STUDIO", color = Color(0xFF48D9CB), fontSize = 11.sp)
            Text("Animation Studio", color = Color.White, fontSize = 25.sp)
            Text(
                "В текущем бесплатном облачном режиме AI-вычисления выполняются удалённо, а телефон остаётся клиентом. Облачный провайдер пока не предоставляет подключённый FireMotion-рендер видео и 3D-анимации. Поэтому генерация роликов временно выключена.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )
            Text(
                "Blockbench работает как редактор моделей. Он не запускает нейросеть и не требует скачивания AI-весов. Редактирование и просмотр проектов выполняются самим приложением.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )
            OutlinedButton(onClick = onOpenBlockbench, modifier = Modifier.fillMaxWidth()) {
                Text("Открыть Blockbench — 3D-редактор")
            }
            Text(
                "Чтобы вернуть облачную генерацию анимации, понадобится отдельный провайдер text-to-video или удалённый Blender-рендер. Бесплатная квота чата не покрывает эти вычисления.",
                color = Color(0xFFADB8CA), fontSize = 11.sp
            )
        }
    }
}
