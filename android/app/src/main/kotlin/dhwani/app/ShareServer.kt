package dhwani.app

import android.content.Context
import android.os.Build
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.Executors

/**
 * Gives this app and chosen songs to phones on the same Wi-Fi or hotspot, while the screen for it is open. Everything is behind a
 * random code that is new each time, and nothing but what was chosen can be asked for.
 */
class ShareServer(private val context: Context) {
    private class Song(val about: JSONObject, val file: File, val cover: File?)
    private class Open(val code: String, val socket: ServerSocket, val songs: List<Song>)

    @Volatile private var now: Open? = null
    private val app get() = context as App

    /** `what` lists the songs: `saved` and `cover` are the addresses they are kept under, the rest is passed on. */
    @Synchronized fun open(what: JSONObject): JSONObject {
        close()
        val given = what.getJSONArray("songs")
        val songs = (0 until given.length()).mapNotNull { i ->
            val song = given.getJSONObject(i)
            val file = app.songs.find(song.getString("saved")) ?: return@mapNotNull null
            val cover = song.optString("cover").takeIf { it.isNotEmpty() }?.let { app.covers.find(it) }
            song.remove("saved")
            val type = kindOf(file)
            val name = song.getString("name").replace(Regex("""[<>:"/\\|?*\x00-\x1f]"""), " ").trim(' ', '.').take(100).ifEmpty { "Song" }
            Song(song.put("name", "$name.${ENDINGS[type]}").put("size", file.length()).put("type", type).put("cover", cover != null), file, cover)
        }
        val code = CharArray(10) { LETTERS[random.nextInt(LETTERS.length)] }.concatToString()
        val socket = ServerSocket()
        socket.reuseAddress = true
        try { socket.bind(InetSocketAddress(SHARE_PORT)) } catch (_: IOException) { socket.bind(InetSocketAddress(0)) }
        val opened = Open(code, socket, songs)
        now = opened
        val workers = Executors.newFixedThreadPool(8)
        Thread({
            try { while (true) socket.accept().let { workers.execute { serve(it, opened) } } } catch (_: IOException) { workers.shutdown() }
        }, "share-server").start()
        return JSONObject().put("count", songs.size).put("bytes", songs.sumOf { it.file.length() })
            .put("addresses", JSONArray(addresses().map { "http://$it:${socket.localPort}/$code" }))
    }

    @Synchronized fun close() {
        now?.socket?.close()
        now = null
    }

    private fun serve(socket: Socket, open: Open) {
        try {
            socket.soTimeout = 30_000
            val r = Request.read(socket) ?: return
            val parts = r.path.split('/').drop(1)
            if (now !== open || parts.firstOrNull() != open.code || r.method !in setOf("GET", "HEAD")) {
                Thread.sleep(300)
                return r.send(404, "This code is no longer valid. Scan the one on the other phone again.")
            }
            val song = parts.getOrNull(2)?.toIntOrNull()?.let { open.songs.getOrNull(it) }
            when (parts.getOrNull(1).orEmpty()) {
                "" -> r.send(200, context.assets.open("share.html").use { it.readBytes() }, "text/html; charset=utf-8", "Cache-Control" to "no-store",
                    "Referrer-Policy" to "no-referrer")
                "icon.png" -> r.send(200, context.assets.open("web/icons/icon-192.png").use { it.readBytes() }, "image/png")
                "list.json" -> r.json(JSONObject().put("from", Build.MODEL).put("songs", JSONArray(open.songs.map { it.about })).toString())
                "dhwani.apk" -> r.send(File(context.applicationInfo.sourceDir), "application/vnd.android.package-archive",
                    "Content-Disposition" to "attachment; filename=\"Dhwani.apk\"")
                "song" -> if (song == null) r.send(404, "Not found") else r.send(song.file, song.about.getString("type"),
                    "Content-Disposition" to "attachment; filename*=UTF-8''" + android.net.Uri.encode(song.about.optString("name", "song")))
                "cover" -> song?.cover?.let { r.send(it, kindOf(it)) } ?: r.send(404, "Not found")
                else -> r.send(404, "Not found")
            }
        } catch (e: IOException) {
            Log.d("Dhwani", "share ended: $e")
        } catch (e: Exception) {
            Log.w("Dhwani", "share", e)
        } finally {
            socket.close()
        }
    }

    /** Where other phones can find this one: its own hotspot first, then Wi-Fi. Never the mobile network. */
    private fun addresses(): List<String> = NetworkInterface.getNetworkInterfaces().toList()
        .filter { it.isUp && !it.isLoopback && !it.isPointToPoint && !it.name.contains(Regex("rmnet|ccmni|pdp|tun|ppp|dummy")) }
        .sortedBy { if (it.name.contains(Regex("ap|swlan|wlan1"))) 0 else 1 }
        .flatMap { net -> net.inetAddresses.toList().filter { it is Inet4Address && it.isSiteLocalAddress }.map { it.hostAddress!! } }

    companion object {
        const val SHARE_PORT = 18128
        private val ENDINGS = mapOf("audio/mpeg" to "mp3", "audio/mp4" to "m4a", "audio/flac" to "flac", "audio/ogg" to "ogg", "audio/wav" to "wav")
        private const val LETTERS = "abcdefghjkmnpqrstuvwxyz23456789" // none that look alike
        private val random = java.security.SecureRandom()
    }
}

/** Ask a phone that shares for something. `from` is the address in its code. */
fun fromPhone(from: String, path: String, use: (type: String, size: Long, body: InputStream) -> Unit) {
    val (host, port, code) = Regex("""http://([\d.]{7,15}):(\d{2,5})/([a-z2-9]{10})""").matchEntire(from)?.destructured ?: error("This is not a code from Dhwani")
    require(isHomeAddress(host)) { "This phone is not on the same Wi-Fi" }
    require(Regex("""list\.json|(song|cover)/\d{1,6}""").matches(path)) { "Not found" }
    Socket().use { socket ->
        try { socket.connect(InetSocketAddress(host, port.toInt()), 6_000) } catch (e: IOException) {
            throw IOException("The other phone can't be reached. Is this phone on its Wi-Fi or hotspot, and is its Share screen open?")
        }
        socket.soTimeout = 30_000
        socket.getOutputStream().write("GET /$code/$path HTTP/1.0\r\nHost: $host:$port\r\n\r\n".toByteArray())
        val answer = socket.getInputStream().buffered()
        fun line() = buildString { while (true) { val c = answer.read(); if (c < 0) throw IOException("cut off"); if (c == '\n'.code) break; if (length < 2000) append(c.toChar()) } }.trim()
        val status = line().split(' ').getOrNull(1)
        val headers = HashMap<String, String>()
        while (true) line().ifEmpty { break }.let { if (headers.size < 50) headers[it.substringBefore(':').lowercase()] = it.substringAfter(':').trim() }
        if (status != "200") throw IOException("This code is no longer valid. Scan the one on the other phone again.")
        use(headers["content-type"] ?: "application/octet-stream", headers["content-length"]?.toLongOrNull() ?: throw IOException("cut off"), answer)
    }
}
