package dhwani.test

import android.content.Context
import android.util.Log
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.io.RandomAccessFile
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URLDecoder
import java.security.SecureRandom
import java.util.concurrent.Executors

const val PORT = 18127 // always the same: the page's saved data belongs to this address
const val ORIGIN = "http://127.0.0.1:$PORT"

/**
 * The server inside the app. Only this phone can reach it, and only the app's own page is answered: other apps and websites on
 * the phone don't have the key, which the page sends as a cookie.
 */
class LocalServer(private val context: Context, private val home: HomeServer, private val downloader: Downloader) {
    val key: String = ByteArray(24).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }
    private val workers = Executors.newCachedThreadPool()

    private class Request(
        val method: String, val target: String, val headers: Map<String, String>, val body: InputStream, val out: OutputStream,
    ) {
        val path = target.substringBefore('?')
        val length = headers["content-length"]?.toLongOrNull() ?: 0
        fun query(name: String) = target.substringAfter('?', "").split('&').firstOrNull { it.startsWith("$name=") }
            ?.let { URLDecoder.decode(it.substringAfter('='), "UTF-8") }.orEmpty()
        fun json() = JSONObject(String(ByteArray(length.coerceAtMost(65_536).toInt()).also { bytes ->
            var at = 0
            while (at < bytes.size) at += body.read(bytes, at, bytes.size - at).also { if (it < 0) throw IOException("cut off") }
        }))
    }

    fun start() {
        val listening = ServerSocket(PORT, 50, InetAddress.getByName("127.0.0.1"))
        Thread({ while (true) listening.accept().let { workers.execute { serve(it) } } }, "local-server").start()
    }

    private fun serve(socket: Socket) {
        try {
            socket.soTimeout = 30_000
            val input = BufferedInputStream(socket.getInputStream())
            val first = line(input).split(' ')
            if (first.size != 3) return
            val (method, target) = first
            val headers = HashMap<String, String>()
            while (true) {
                val header = line(input).ifEmpty { break }
                headers[header.substringBefore(':').trim().lowercase()] = header.substringAfter(':').trim()
                if (headers.size > 100) return
            }
            val request = Request(method, target, headers, input, socket.getOutputStream())
            val cookies = headers["cookie"].orEmpty().split(';').map { it.trim() }
            val origin = headers["origin"]
            when {
                headers["host"] != "127.0.0.1:$PORT" || (origin != null && origin != ORIGIN) || "key=$key" !in cookies -> text(request, 403, "Only for the Dhwani app")
                request.path.startsWith("/api/") -> pass(request)
                request.path.startsWith("/local/") -> local(request)
                method == "GET" -> page(request)
                else -> text(request, 405, "")
            }
        } catch (e: IOException) {
            Log.d("Dhwani", "connection ended: $e") // the page stopped listening, as players do all the time
        } catch (e: Exception) {
            Log.w("Dhwani", "request failed", e)
        } finally {
            socket.close()
        }
    }

    private fun line(input: InputStream): String {
        val text = StringBuilder()
        while (true) {
            val c = input.read()
            if (c < 0) throw IOException("closed")
            if (c == '\n'.code) return text.toString().trimEnd('\r')
            if (text.length > 16_384) throw IOException("header too long")
            text.append(c.toChar())
        }
    }

    private fun head(r: Request, status: Int, headers: List<Pair<String, String>>) = r.out.write(
        ("HTTP/1.1 $status -\r\n" + headers.joinToString("") { "${it.first}: ${it.second}\r\n" } + "Connection: close\r\n\r\n").toByteArray(Charsets.ISO_8859_1)
    )

    private fun text(r: Request, status: Int, body: String, type: String = "text/plain") = body.toByteArray().let {
        head(r, status, listOf("Content-Type" to "$type; charset=utf-8", "Content-Length" to "${it.size}", "Cache-Control" to "no-store"))
        r.out.write(it)
    }

    private fun page(r: Request) {
        val name = if (r.path == "/") "index.html" else r.path.drop(1)
        val bytes = try { context.assets.open("web/$name").use { it.readBytes() } } catch (_: IOException) { return text(r, 404, "Not found") }
        head(r, 200, listOf("Content-Type" to "text/html; charset=utf-8", "Content-Length" to "${bytes.size}", "Cache-Control" to "no-store"))
        r.out.write(bytes)
    }

    private fun local(r: Request) {
        try {
            when ("${r.method} ${r.path}") {
                "GET /local/status" -> text(r, 200, JSONObject().put("laptop", home.address ?: "").put("downloader", downloader.about()).toString(), "application/json")
                "GET /local/songs" -> text(r, 200, downloader.songs().toString(), "application/json")
                "GET /local/search" -> text(r, 200, downloader.search(r.query("q")), "application/json")
                "GET /local/log" -> text(r, 200, downloader.log())
                "POST /local/download" -> text(r, 200, downloader.download(r.json().getString("id")).toString(), "application/json")
                "POST /local/test-songs" -> text(r, 200, downloader.makeTestSongs().toString(), "application/json")
                "POST /local/update" -> text(r, 200, downloader.update(), "application/json")
                "POST /local/pair" -> r.json().let {
                    home.pair(it.getString("host"), it.getInt("http"), it.getInt("https"), it.getString("fingerprint"))
                    text(r, 200, "{}", "application/json")
                }
                "GET /local/song" -> downloader.file(r.query("name"))?.let { file(r, it) } ?: text(r, 404, "Not found")
                else -> text(r, 404, "Not found")
            }
        } catch (e: IOException) {
            if (r.path == "/local/song") throw e else failed(r, e)
        } catch (e: Exception) {
            failed(r, e)
        }
    }

    private fun failed(r: Request, e: Exception) {
        Log.w("Dhwani", r.path, e)
        text(r, 500, e.message ?: e.toString())
    }

    private fun file(r: Request, file: File) {
        val size = file.length()
        val asked = Regex("""bytes=(\d+)-(\d*)""").matchEntire(r.headers["range"].orEmpty())
        val from = asked?.groupValues?.get(1)?.toLong() ?: 0
        val to = asked?.groupValues?.get(2)?.toLongOrNull()?.coerceAtMost(size - 1) ?: (size - 1)
        if (from > to) return head(r, 416, listOf("Content-Range" to "bytes */$size", "Content-Length" to "0"))
        head(r, if (asked == null) 200 else 206, buildList {
            add("Content-Type" to "audio/mp4"); add("Accept-Ranges" to "bytes"); add("Content-Length" to "${to - from + 1}")
            if (asked != null) add("Content-Range" to "bytes $from-$to/$size")
        })
        RandomAccessFile(file, "r").use { open ->
            open.seek(from)
            val part = ByteArray(65_536)
            var left = to - from + 1
            while (left > 0) {
                val n = open.read(part, 0, minOf(left, part.size.toLong()).toInt())
                if (n < 0) break
                r.out.write(part, 0, n)
                left -= n
            }
        }
    }

    /**
     * Pass an /api request on to the laptop. Host is the laptop's own address. Origin is the laptop's too, but only because this
     * request was already found to come from the app's own page: the laptop's check keeps its meaning.
     */
    private fun pass(r: Request) {
        val to = try { home.open(r.target) } catch (e: IllegalStateException) { return text(r, 503, e.message!!) }
        try {
            to.requestMethod = r.method
            for (name in listOf("accept", "content-type", "range", "if-range", "if-none-match", "if-modified-since")) {
                r.headers[name]?.let { to.setRequestProperty(name, it) }
            }
            to.setRequestProperty("Accept-Encoding", "identity") // lengths and ranges must stay true
            if ("origin" in r.headers) to.setRequestProperty("Origin", "https://${home.address}")
            if (r.length > 0) {
                to.doOutput = true
                to.setFixedLengthStreamingMode(r.length)
                to.outputStream.use { out ->
                    val part = ByteArray(65_536)
                    var left = r.length
                    while (left > 0) {
                        val n = r.body.read(part, 0, minOf(left, part.size.toLong()).toInt())
                        if (n < 0) throw IOException("cut off")
                        out.write(part, 0, n)
                        left -= n
                    }
                }
            }
            val status = to.responseCode
            val skip = setOf("connection", "transfer-encoding", "keep-alive", "content-encoding")
            head(r, status, to.headerFields.filterKeys { it != null && it.lowercase() !in skip && !it.startsWith("X-Android") }
                .flatMap { (name, values) -> values.map { name to it } })
            (if (status >= 400) to.errorStream else to.inputStream)?.use { it.copyTo(r.out, 65_536) }
        } catch (e: javax.net.ssl.SSLException) {
            Log.w("Dhwani", "not trusted", e)
            text(r, 502, "The laptop's certificate is not trusted: ${e.message}")
        } catch (e: java.net.ConnectException) {
            text(r, 502, "The laptop can't be reached")
        } catch (e: java.net.SocketTimeoutException) {
            text(r, 504, "The laptop does not answer")
        } finally {
            to.disconnect()
        }
    }
}
