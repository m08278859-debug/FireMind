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
import androidx.compose.material3.Button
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
        val endpoint = intent.getStringExtra(FireMotionCloudActivity.EXTRA_ENDPOINT).orEmpty()
        val apiKey = intent.getStringExtra(FireMotionCloudActivity.EXTRA_API_KEY).orEmpty()
        val installId = intent.getStringExtra(FireMotionCloudActivity.EXTRA_INSTALL_ID).orEmpty()
        setContent {
            MaterialTheme {
                AnimationHubScreen(
                    onOpenFireMotion = {
                        startActivity(
                            Intent(this, FireMotionCloudActivity::class.java)
                                .putExtra(FireMotionCloudActivity.EXTRA_ENDPOINT, endpoint)
                                .putExtra(FireMotionCloudActivity.EXTRA_API_KEY, apiKey)
                                .putExtra(FireMotionCloudActivity.EXTRA_INSTALL_ID, installId)
                        )
                    },
                    onOpenBlockbench = {
                        startActivity(Intent(this, AnimationActivity::class.java))
                    }
                )
            }
        }
    }
}

@Composable
private fun AnimationHubScreen(
    onOpenFireMotion: () -> Unit,
    onOpenBlockbench: () -> Unit
) {
    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Text("FIREMIND • CREATIVE STUDIO", color = Color(0xFF48D9CB), fontSize = 11.sp)
            Text("Animation Studio", color = Color.White, fontSize = 25.sp)
            Text(
                "FireMotion — единая облачная студия анимации. Ты описываешь результат один раз, а система сама выбирает подходящий внутренний движок. Телефон работает как интерфейс, вычисления выполняются на подключённых облачных сервисах.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )
            Button(onClick = onOpenFireMotion, modifier = Modifier.fillMaxWidth()) {
                Text("Открыть FireMotion — AI-анимация")
            }
            OutlinedButton(onClick = onOpenBlockbench, modifier = Modifier.fillMaxWidth()) {
                Text("Открыть Blockbench — 3D-редактор")
            }
            Text(
                "FireMotion объединяет две модели 3D-движения и видеорендер под одним интерфейсом. Blender может импортировать GLB/BVH/FBX, Blockbench остаётся редактором. Автоматическая сборка полноценного фильма, лицевой анимации, звука и монтажа ещё не реализована.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )
        }
    }
}
