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
                "FireMotion — бесплатная 3D-студия. Ты описываешь ролик один раз, а собственный сервер FireMind создаёт сцену в Blender и рендерит MP4. Платные API и другие устройства не используются.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )
            Button(onClick = onOpenFireMotion, modifier = Modifier.fillMaxWidth()) {
                Text("Открыть FireMotion — бесплатная 3D-анимация")
            }
            OutlinedButton(onClick = onOpenBlockbench, modifier = Modifier.fillMaxWidth()) {
                Text("Открыть Blockbench — 3D-редактор")
            }
            Text(
                "FireMotion создаёт оригинального стилизованного персонажа, студийную сцену, освещение, движение камеры и анимацию. Можно скачать MP4 или ZIP с редактируемым Blender-проектом. Сложная мимика, речь и индивидуальные персонажи пока не поддерживаются.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )
        }
    }
}
