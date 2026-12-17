package com.firemind.app

import android.net.Uri
import android.os.Bundle
import android.util.Base64
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.webkit.WebViewAssetLoader
import java.io.ByteArrayInputStream

class AnimationActivity : ComponentActivity() {
    private data class PendingExport(
        val fileName: String,
        val mimeType: String,
        val bytes: ByteArray
    )

    private var editor: WebView? = null
    private var pendingFileCallback: ValueCallback<Array<Uri>>? = null
    private var pendingExport: PendingExport? = null

    private val openDocument = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        pendingFileCallback?.onReceiveValue(uri?.let { arrayOf(it) })
        pendingFileCallback = null
    }

    private val createDocument = registerForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri ->
        val export = pendingExport
        pendingExport = null
        if (uri == null || export == null) return@registerForActivityResult
        try {
            val stream = contentResolver.openOutputStream(uri)
                ?: throw IllegalStateException("Не удалось открыть выбранное место.")
            stream.use { it.write(export.bytes) }
            Toast.makeText(this, "Файл сохранён", Toast.LENGTH_LONG).show()
        } catch (error: Exception) {
            Toast.makeText(
                this,
                "Ошибка сохранения: " + (error.message ?: "неизвестная ошибка"),
                Toast.LENGTH_LONG
            ).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        val webView = WebView(this)
        editor = webView
        webView.layoutParams = ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.MATCH_PARENT
        )

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            allowFileAccess = false
            allowContentAccess = true
            javaScriptCanOpenWindowsAutomatically = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            useWideViewPort = true
            loadWithOverviewMode = true
            setSupportZoom(true)
            builtInZoomControls = true
            displayZoomControls = false
            cacheMode = WebSettings.LOAD_DEFAULT
        }

        webView.addJavascriptInterface(EditorBridge(), "FireMindNative")
        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView?,
                request: WebResourceRequest
            ): WebResourceResponse? {
                val localResponse = assetLoader.shouldInterceptRequest(request.url)
                if (localResponse != null) return localResponse

                val scheme = request.url.scheme
                if (scheme == "data" || scheme == "blob" || scheme == "about") return null

                // No network access is allowed from the bundled editor.
                return WebResourceResponse(
                    "text/plain",
                    "utf-8",
                    ByteArrayInputStream(ByteArray(0))
                )
            }

            override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest
            ): Boolean {
                return request.url.host != "appassets.androidplatform.net"
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                view?.evaluateJavascript(EXPORT_BRIDGE_SCRIPT, null)
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams
            ): Boolean {
                pendingFileCallback?.onReceiveValue(null)
                pendingFileCallback = filePathCallback
                openDocument.launch(arrayOf("*/*"))
                return true
            }
        }

        setContentView(webView)
        webView.loadUrl("https://appassets.androidplatform.net/assets/blockbench/index.html")

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                val current = editor
                if (current != null && current.canGoBack()) {
                    current.goBack()
                } else {
                    finish()
                }
            }
        })
    }

    private fun acceptExport(fileName: String, mimeType: String, encoded: String) {
        runOnUiThread {
            if (encoded.length > MAX_EXPORT_BASE64_CHARS) {
                Toast.makeText(this, "Файл слишком большой для экспорта через редактор.", Toast.LENGTH_LONG).show()
                return@runOnUiThread
            }

            try {
                val bytes = Base64.decode(encoded, Base64.DEFAULT)
                val safeName = fileName
                    .substringAfterLast('/')
                    .substringAfterLast(92.toChar())
                    .replace(Regex("[^A-Za-z0-9._-]"), "_")
                    .take(100)
                    .ifBlank { "firemind-export.bbmodel" }
                val safeMime = mimeType.takeIf { it.contains("/") && it.length <= 100 }
                    ?: "application/octet-stream"
                pendingExport = PendingExport(safeName, safeMime, bytes)
                createDocument.launch(safeName)
            } catch (error: Exception) {
                Toast.makeText(this, "Не удалось подготовить файл экспорта.", Toast.LENGTH_LONG).show()
            }
        }
    }

    override fun onDestroy() {
        pendingFileCallback?.onReceiveValue(null)
        pendingFileCallback = null
        editor?.apply {
            stopLoading()
            loadUrl("about:blank")
            removeJavascriptInterface("FireMindNative")
            clearHistory()
            removeAllViews()
            destroy()
        }
        editor = null
        super.onDestroy()
    }

    private inner class EditorBridge {
        @JavascriptInterface
        fun exportFile(fileName: String, mimeType: String, base64Data: String) {
            acceptExport(fileName, mimeType, base64Data)
        }
    }

    companion object {
        private const val MAX_EXPORT_BASE64_CHARS = 32 * 1024 * 1024

        private val EXPORT_BRIDGE_SCRIPT = """
            (function () {
              if (window.__firemindExportBridgeInstalled || !window.FireMindNative) return;
              window.__firemindExportBridgeInstalled = true;
              const originalCreateObjectURL = URL.createObjectURL.bind(URL);
              const blobs = new Map();
              URL.createObjectURL = function (object) {
                const url = originalCreateObjectURL(object);
                if (object instanceof Blob) blobs.set(url, object);
                return url;
              };
              document.addEventListener('click', function (event) {
                const element = event.target instanceof Element ? event.target.closest('a[download]') : null;
                if (!element) return;
                const blob = blobs.get(element.href);
                if (!blob) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                blob.arrayBuffer().then(function (buffer) {
                  const bytes = new Uint8Array(buffer);
                  let binary = '';
                  const chunkSize = 0x8000;
                  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
                    binary += String.fromCharCode.apply(null, bytes.subarray(offset, offset + chunkSize));
                  }
                  window.FireMindNative.exportFile(
                    element.download || 'firemind-export.bbmodel',
                    blob.type || 'application/octet-stream',
                    btoa(binary)
                  );
                }).catch(function (error) {
                  console.error('FireMind export bridge failed', error);
                });
              }, true);
            })();
        """.trimIndent()
    }
}
