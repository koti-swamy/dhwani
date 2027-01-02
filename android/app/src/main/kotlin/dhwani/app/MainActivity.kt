package dhwani.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.Application
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.ConsoleMessage
import android.webkit.CookieManager
import android.webkit.HttpAuthHandler
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.WebViewDatabase
import android.widget.EditText
import android.widget.FrameLayout
import androidx.webkit.WebViewCompat
import org.json.JSONObject
import java.io.File
import kotlin.concurrent.thread

class App : Application() {
    lateinit var songs: Store
    lateinit var covers: Store
    lateinit var home: HomeServer
    lateinit var share: ShareServer
    lateinit var server: LocalServer

    /** Sends a message to the page. Null until the page says that it listens. */
    @Volatile var toPage: ((String) -> Unit)? = null
        set(now) {
            field = now
            if (now != null) synchronized(waiting) { waiting.forEach(now); waiting.clear() }
        }
    private val waiting = mutableListOf<String>()

    fun tell(what: String, vararg with: Pair<String, Any>) {
        val message = JSONObject().put("do", what).apply { with.forEach { put(it.first, it.second) } }.toString()
        synchronized(waiting) { toPage?.invoke(message) ?: waiting.add(message) }
    }

    override fun onCreate() {
        super.onCreate()
        songs = Store(File(filesDir, "saved/songs"))
        covers = Store(File(filesDir, "saved/covers"))
        home = HomeServer(this)
        share = ShareServer(this)
        server = LocalServer(this, home, Downloader(this), share).apply { start() }
    }
}

class MainActivity : Activity() {
    private lateinit var web: WebView
    private var wantsMicrophone: PermissionRequest? = null
    private var wantsFiles: ValueCallback<Array<Uri>>? = null
    private val app get() = application as App

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        WebView.setWebContentsDebuggingEnabled(applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
        web = WebView(this)
        web.setBackgroundColor(0xFF181312.toInt())
        val frame = FrameLayout(this).apply { setBackgroundColor(0xFF181312.toInt()); addView(web) }
        frame.setOnApplyWindowInsetsListener { view, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                WindowInsets.CONSUMED
            } else insets
        }
        setContentView(frame)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.mediaPlaybackRequiresUserGesture = false // the next song starts by itself
        web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false) // also with the screen off
        web.webViewClient = Pages()
        web.webChromeClient = Chrome()
        WebViewCompat.addWebMessageListener(web, "DhwaniApp", setOf(ORIGIN)) { _, message, _, mainFrame, reply ->
            if (mainFrame) heard(JSONObject(message.data ?: "{}")) { text -> runOnUiThread { reply.postMessage(text) } }
        }
        CookieManager.getInstance().setCookie(ORIGIN, "key=${app.server.key}; HttpOnly; SameSite=Strict; Path=/") { web.loadUrl("$ORIGIN/") }
        if (Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(0) { back() }
        if (state == null) look(intent)
    }

    private fun heard(said: JSONObject, answer: (String) -> Unit) {
        when (said.optString("say")) {
            "hello" -> { app.share.close(); app.toPage = answer }
            "now" -> try {
                val service = Intent(this, PlayerService::class.java)
                if (said.optString("state") == "none") stopService(service) else startForegroundService(service.putExtra("now", said.toString()))
            } catch (e: IllegalStateException) {
                Log.w("Dhwani", "the player could not start in the background", e)
            }
            "awake" -> if (said.optBoolean("on")) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            "hotspot" -> open(Intent(android.provider.Settings.ACTION_WIRELESS_SETTINGS))
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        look(intent)
    }

    /** Opened by a link: from the laptop's page for phones, from a phone that shares, or shared by the YouTube app. */
    private fun look(intent: Intent) {
        val link = intent.data
        when {
            intent.action == Intent.ACTION_SEND -> Regex("""https?://\S+""").find(intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty())?.let { app.tell("link", "url" to it.value) }
            link?.scheme != "dhwani" -> {}
            link.host == "take" -> app.tell("take", "from" to link.getQueryParameter("from").orEmpty())
            link.host == "connect" -> connect(link)
        }
    }

    /** Any website can open such a link, so nothing happens before the user agrees. */
    private fun connect(link: Uri) {
        val host = link.getQueryParameter("host").orEmpty()
        val ports = listOf("http", "https").map { link.getQueryParameter(it)?.toIntOrNull()?.takeIf { port -> port in 1..65535 } }
        val mark = link.getQueryParameter("mark").orEmpty()
        if (!Regex("""[\w-]{43}""").matches(mark) || null in ports || !isHomeAddress(host)) return say("This is not a code from Dhwani on your computer.")
        AlertDialog.Builder(this).setTitle("Connect to your computer?")
            .setMessage("Dhwani will use the songs of the computer at $host." + if (app.home.address == null) "" else "\n\nIt takes the place of the one that is connected now.")
            .setNegativeButton("Cancel", null)
            .setPositiveButton("Connect") { _, _ ->
                thread {
                    try {
                        app.home.pair(host, ports[0]!!, ports[1]!!, mark)
                        runOnUiThread { web.loadUrl("$ORIGIN/") }
                    } catch (e: Exception) {
                        Log.w("Dhwani", "connect", e)
                        val why = if (e is java.io.IOException) "The computer can't be reached. Is this phone on the same Wi-Fi?" else e.message
                        runOnUiThread { say(why ?: "It did not work.") }
                    }
                }
            }.show()
    }

    private fun say(text: String) { if (!isFinishing) AlertDialog.Builder(this).setMessage(text).setPositiveButton("OK", null).show() }

    private fun open(intent: Intent) = try { startActivity(intent) } catch (e: android.content.ActivityNotFoundException) { Log.w("Dhwani", "$e") }

    private inner class Pages : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (request.url.toString().startsWith("$ORIGIN/")) return false
            if (request.url.scheme == "https" && request.hasGesture()) open(Intent(Intent.ACTION_VIEW, request.url))
            return true
        }

        /** The laptop's password, if it has one. Android keeps it for the next time. */
        override fun onReceivedHttpAuthRequest(view: WebView, handler: HttpAuthHandler, host: String, realm: String) {
            val memory = WebViewDatabase.getInstance(this@MainActivity)
            val known = memory.getHttpAuthUsernamePassword(host, realm)
            if (handler.useHttpAuthUsernamePassword() && known != null) return handler.proceed(known[0], known[1])
            val field = EditText(this@MainActivity).apply { inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD }
            AlertDialog.Builder(this@MainActivity).setTitle("Password of your Dhwani").setView(field).setCancelable(false)
                .setNegativeButton("Cancel") { _, _ -> handler.cancel() }
                .setPositiveButton("OK") { _, _ ->
                    memory.setHttpAuthUsernamePassword(host, realm, "dhwani", field.text.toString())
                    handler.proceed("dhwani", field.text.toString())
                }.show()
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onConsoleMessage(message: ConsoleMessage) = true.also { Log.i("DhwaniPage", message.message()) }

        override fun onPermissionRequest(request: PermissionRequest) {
            val microphone = PermissionRequest.RESOURCE_AUDIO_CAPTURE
            if (request.origin.toString().trimEnd('/') != ORIGIN || request.resources.toList() != listOf(microphone)) return request.deny()
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) return request.grant(arrayOf(microphone))
            wantsMicrophone?.deny()
            wantsMicrophone = request
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
        }

        override fun onShowFileChooser(view: WebView, chosen: ValueCallback<Array<Uri>>, about: FileChooserParams): Boolean {
            wantsFiles?.onReceiveValue(null)
            wantsFiles = chosen
            val pick = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(if (about.acceptTypes.any { it.contains("audio") }) "audio/*" else "*/*")
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, about.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
            @Suppress("DEPRECATION")
            return try { startActivityForResult(pick, 1); true } catch (e: android.content.ActivityNotFoundException) { wantsFiles = null; false }
        }
    }

    @Deprecated("The newer way needs another library")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        val many = data?.clipData?.let { clip -> (0 until clip.itemCount).map { clip.getItemAt(it).uri } } ?: listOfNotNull(data?.data)
        wantsFiles?.onReceiveValue(if (result == RESULT_OK) many.toTypedArray() else null)
        wantsFiles = null
    }

    /** Back closes what is open in the page. Otherwise the app goes to the background: closing it would stop the music. */
    private fun back() = web.evaluateJavascript(
        "(() => { const open = document.querySelector('[role=dialog]'); open && dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return !!open })()"
    ) { if (it != "true") moveTaskToBack(true) }

    @Deprecated("Used before Android 13")
    override fun onBackPressed() { back() }

    override fun onRequestPermissionsResult(code: Int, names: Array<String>, results: IntArray) {
        val request = wantsMicrophone ?: return
        wantsMicrophone = null
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) else request.deny()
    }

    override fun onDestroy() {
        app.toPage = null
        app.share.close()
        stopService(Intent(this, PlayerService::class.java))
        web.destroy()
        super.onDestroy()
    }
}
