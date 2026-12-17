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
        setContent {
            MaterialTheme {
                AnimationHubScreen(
                    onOpenImageGenerator = {
                        startActivity(Intent(this, LocalImageGenerationActivity::class.java))
                    },
                    onOpenMotionGenerator = {
                        startActivity(Intent(this, MotionGenerationActivity::class.java))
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
    onOpenImageGenerator: () -> Unit,
    onOpenMotionGenerator: () -> Unit,
    onOpenBlockbench: () -> Unit
) {
    Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090D16)) {
        Column(
            modifier = Modifier.fillMaxSize().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Text("FIREMIND ANIMATION", color = Color.White, fontSize = 22.sp)
            Text(
                "Локальная студия. После установки моделей генерация изображений работает без интернета.",
                color = Color(0xFFADB8CA), fontSize = 13.sp
            )
            Button(onClick = onOpenImageGenerator, modifier = Modifier.fillMaxWidth()) {
                Text("AI — создать персонажа, фон или текстуру")
            }
            Button(onClick = onOpenMotionGenerator, modifier = Modifier.fillMaxWidth()) {
                Text("FireMotion — отдельная модель генерации движений")
            }
            OutlinedButton(onClick = onOpenBlockbench, modifier = Modifier.fillMaxWidth()) {
                Text("Открыть Blockbench — 3D-редактор")
            }
            Text(
                "DreamShaper создаёт изображения и текстурные заготовки. FireMotion создаёт движения человеческого скелета по тексту. Blockbench позволяет редактировать 3D-модель и импортировать движения.",
                color = Color(0xFFADB8CA), fontSize = 12.sp
            )
        }
    }
}
