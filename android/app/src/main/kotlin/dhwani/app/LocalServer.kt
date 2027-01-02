package dhwani.app

import android.content.Context
import android.os.StatFs
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.SecureRandom
import java.util.concurrent.Executors
import javax.net.ssl.SSLException

const val PORT = 18127 // always the same: the page's saved data belongs to this address
const val ORIGIN = "http://127.0.0.1:$PORT"

fun secret(bytes: Int) = ByteArray(bytes).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }

/**
 * The server inside the app. Only this phone can reach it, and only the app's own page is answered: other apps and websites on
 * the phone don't have the key, which the page sends as a cookie.
 */
class LocalServer(private val context: Context, private val home: HomeServer, private val downloader: Downloader, private val share: ShareServer) {
    val key = secret(24)
    private val workers = Executors.newCachedThreadPool()

    fun start() {
        val listening = ServerSocket(PORT, 50, InetAddress.getByName("127.0.0.1"))
        Thread({ while (true) listening.accept().let { workers.execute { serve(it) } } }, "local-server").start()
    }

    private fun serve(socket: Socket) {
        try {
            socket.soTimeout = 30_000
            val r = Request.read(socket) ?: return
            val cookies = r.headers["cookie"].orEmpty().split(';').map { it.trim() }
            val origin = r.headers["origin"]
            when {
                r.headers["host"] != "127.0.0.1:$PORT" || (origin != null && origin != ORIGIN) || "key=$key" !in cookies -> r.send(403, "Only for the Dhwani app")
                r.path.startsWith("/api/") -> pass(r)
                r.path.startsWith("/local/") -> local(r)
                r.method == "GET" -> page(r)
                else -> r.send(405, "")
            }
        } catch (e: IOException) {
            Log.d("Dhwani", "connection ended: $e") // the page stopped listening, as players do all the time
        } catch (e: Exception) {
            Log.w("Dhwani", "request failed", e)
        } finally {
            socket.close()
        }
    }

    private fun page(r: Request) = asset(r, if (r.path == "/") "index.html" else r.path.drop(1))

    private fun asset(r: Request, name: String) {
        val bytes = try { context.assets.open("web/$name").use { it.readBytes() } } catch (_: IOException) { return r.send(404, "Not found") }
        val type = when (name.substringAfterLast('.')) {
            "html" -> "text/html; charset=utf-8"
            "js" -> "text/javascript; charset=utf-8"
            "css" -> "text/css; charset=utf-8"
            "png" -> "image/png"
            "jpg" -> "image/jpeg"
            "svg" -> "image/svg+xml"
            "txt" -> "text/plain; charset=utf-8"
            else -> "application/octet-stream"
        }
        r.send(200, bytes, type, "Cache-Control" to if (name.startsWith("assets/") || name.startsWith("scenes/")) "max-age=31536000, immutable" else "no-store")
    }

    private fun local(r: Request) {
        try {
            when {
                r.path.startsWith("/local/saved/") -> saved(r)
                r.path.startsWith("/local/stream/") -> app.songs.find(r.path)?.let { r.send(it, kindOf(it)) } ?: r.send(404, "Not found")
                r.path.startsWith("/local/cover/") -> app.covers.find(r.path)?.let { r.send(it, kindOf(it)) } ?: r.send(404, "Not found")
                else -> when ("${r.method} ${r.path}") {
                    "GET /local/status" -> r.json(status().toString())
                    "POST /local/forgotten" -> { home.isOther = false; r.json("{}") }
                    "GET /local/search" -> r.json(downloader.search(r.query("q")))
                    "POST /local/download" -> r.json(downloader.download(r.query("id")))
                    "GET /local/progress" -> r.json("${downloader.progress()}")
                    "GET /local/downloaded" -> downloader.file()?.let { r.send(it, kindOf(it)) } ?: r.send(404, "Not found")
                    "GET /local/downloaded-cover" -> downloader.cover()?.let { r.send(it, "image/jpeg") } ?: r.send(404, "Not found")
                    "GET /local/downloader" -> r.json(downloader.about())
                    "GET /local/log" -> r.send(200, downloader.log())
                    "POST /local/update" -> { installFromLaptop(context, home); r.json("{}") }
                    "POST /local/share" -> r.json(share.open(JSONObject(r.text())).toString())
                    "DELETE /local/share" -> { share.close(); r.json("{}") }
                    "GET /local/take" -> take(r)
                    else -> r.send(404, "Not found")
                }
            }
        } catch (e: IOException) {
            if (r.method == "GET" && r.path != "/local/take") throw e else failed(r, e)
        } catch (e: Exception) {
            failed(r, e)
        }
    }

    private val app get() = context as App

    private fun failed(r: Request, e: Exception) {
        Log.w("Dhwani", r.path, e)
        r.send(500, JSONObject().put("detail", e.message ?: e.toString()).toString(), "application/json")
    }

    private fun status(): JSONObject {
        val version = context.packageManager.getPackageInfo(context.packageName, 0).versionName
        return JSONObject().put("version", version).put("laptop", home.address ?: "").put("other", home.isOther)
            .put("used", app.songs.bytes()).put("free", StatFs(context.filesDir.path).availableBytes)
    }

    /** What the page would otherwise keep in the browser's own storage: its songs, and the covers of those only this phone has. */
    private fun saved(r: Request) {
        val store = when (r.path.removePrefix("/local/saved/")) { "songs" -> app.songs; "covers" -> app.covers; else -> return r.send(404, "Not found") }
        val address = r.query("u")
        when (r.method) {
            "GET" -> if (address.isEmpty()) r.json(JSONArray(store.addresses()).toString())
                else store.find(address)?.let { r.send(it, kindOf(it)) } ?: r.send(404, "Not found")
            "PUT" -> { store.put(address) { r.copyBody(it) }; r.json("{}") }
            "DELETE" -> { store.remove(address); r.json("{}") }
            else -> r.send(405, "")
        }
    }

    /** From another phone that is sharing: the page itself can't, since that phone has no https. */
    private fun take(r: Request) = fromPhone(r.query("from"), r.query("path")) { type, size, body ->
        r.head(200, listOf("Content-Type" to type, "Content-Length" to "$size"))
        r.stream(body)
    }

    /** A cover of the library, also when the laptop is off. */
    private fun cover(r: Request) {
        if (r.path.startsWith("/api/covers/scene/")) return asset(r, "scenes/" + r.path.substringAfterLast('/'))
        app.covers.find(r.target)?.let { return r.send(it, kindOf(it), "Cache-Control" to "max-age=86400") }
        pass(r, app.covers)
    }

    /** A picture for the lock screen. */
    fun picture(address: String): ByteArray? = try {
        app.covers.find(address)?.readBytes() ?: when {
            address.startsWith("/api/covers/") -> home.open(address).let { to -> try { to.inputStream.use { it.readBytes() } } finally { to.disconnect() } }
            address.startsWith("/") -> context.assets.open("web$address").use { it.readBytes() }
            else -> null
        }
    } catch (e: Exception) { null }

    /**
     * Pass an /api request on to the laptop. Host is the laptop's own address. Origin is the laptop's too, but only because this
     * request was already found to come from the app's own page: the laptop's check keeps its meaning.
     *
     * If the laptop can't be reached, the connection just ends. To the page that is the same as a laptop that is off.
     */
    private fun pass(r: Request, keep: Store? = null) {
        if (keep == null && r.method == "GET" && r.path.startsWith("/api/covers/") && r.target.length <= 200) return cover(r)
        if (home.address == null) return
        val to = home.open(r.target)
        try {
            to.requestMethod = r.method
            r.headers.filterKeys { it in PASSED || it.startsWith("x-dhwani-") }.forEach { (name, value) -> to.setRequestProperty(name, value) }
            to.setRequestProperty("Accept-Encoding", "identity") // lengths and ranges must stay true
            if ("origin" in r.headers) to.setRequestProperty("Origin", "https://${home.address}")
            if (r.length > 0) {
                to.doOutput = true
                to.setFixedLengthStreamingMode(r.length)
                to.outputStream.use { r.copyBody(it) }
            }
            val status = to.responseCode
            val headers = to.headerFields.filterKeys { it != null && it.lowercase() !in DROPPED && !it.startsWith("X-Android") }
                .flatMap { (name, values) -> values.map { name to it } }
            if (keep != null && status == 200) {
                keep.put(r.target, to.inputStream)
                return keep.find(r.target)!!.let { r.send(it, kindOf(it)) }
            }
            r.head(status, headers)
            (if (status >= 400) to.errorStream else to.inputStream)?.use { r.stream(it) }
        } catch (e: SSLException) {
            Log.w("Dhwani", "the laptop is not trusted", e)
        } finally {
            to.disconnect()
        }
    }

    companion object {
        private val PASSED = setOf("accept", "authorization", "content-type", "range", "if-range", "if-none-match", "if-modified-since")
        private val DROPPED = setOf("connection", "transfer-encoding", "keep-alive", "content-encoding")
    }
}
