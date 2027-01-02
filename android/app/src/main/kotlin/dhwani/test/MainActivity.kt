package dhwani.test

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.Application
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.os.Bundle
import android.util.Log
import android.view.WindowInsets
import android.webkit.ConsoleMessage
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewCompat

class App : Application() {
    lateinit var server: LocalServer

    /** Sends the lock screen's buttons to the page. */
    @Volatile var toPage: ((String) -> Unit)? = null

    override fun onCreate() {
        super.onCreate()
        server = LocalServer(this, HomeServer(this), Downloader(this)).apply { start() }
    }
}

class MainActivity : Activity() {
    private lateinit var web: WebView
    private var wantsMicrophone: PermissionRequest? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val app = application as App
        WebView.setWebContentsDebuggingEnabled(applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
        web = WebView(this)
        web.setBackgroundColor(0xFF181312.toInt())
        web.setOnApplyWindowInsetsListener { view, insets ->
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            }
            insets
        }
        setContentView(android.widget.FrameLayout(this).apply { addView(web) })
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.mediaPlaybackRequiresUserGesture = false // the next song starts by itself
        web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false) // also with the screen off
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = !request.url.toString().startsWith("$ORIGIN/")
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onConsoleMessage(message: ConsoleMessage) = true.also { Log.i("DhwaniPage", message.message()) }
            override fun onPermissionRequest(request: PermissionRequest) {
                val microphone = PermissionRequest.RESOURCE_AUDIO_CAPTURE
                if (request.origin.toString().trimEnd('/') != ORIGIN || request.resources.toList() != listOf(microphone)) return request.deny()
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) return request.grant(arrayOf(microphone))
                wantsMicrophone = request
                requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
            }
        }
        WebViewCompat.addWebMessageListener(web, "DhwaniApp", setOf(ORIGIN)) { _, message, _, _, reply ->
            app.toPage = { text -> runOnUiThread { reply.postMessage(text) } }
            message.data?.takeIf { it != "hello" }?.let { startForegroundService(Intent(this, PlayerService::class.java).putExtra("now", it)) }
        }
        CookieManager.getInstance().setCookie(ORIGIN, "key=${app.server.key}; HttpOnly; SameSite=Strict; Path=/") { web.loadUrl("$ORIGIN/") }
        keepPlayingOnBack()
    }

    private fun keepPlayingOnBack() {
        if (android.os.Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(0) { moveTaskToBack(true) }
    }

    @Deprecated("Used before Android 13")
    override fun onBackPressed() { moveTaskToBack(true) } // closing the page would stop the music

    override fun onRequestPermissionsResult(code: Int, names: Array<String>, results: IntArray) {
        val request = wantsMicrophone ?: return
        wantsMicrophone = null
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) else request.deny()
    }

    override fun onDestroy() {
        (application as App).toPage = null
        stopService(Intent(this, PlayerService::class.java))
        web.destroy()
        super.onDestroy()
    }
}
