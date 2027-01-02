package dhwani.app

import java.io.BufferedInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.io.RandomAccessFile
import java.net.Socket
import java.net.URLDecoder

/** One request to a server inside this app, and how to answer it. Every connection carries a single request. */
class Request(val method: String, val target: String, val headers: Map<String, String>, val body: InputStream, private val out: OutputStream) {
    val path = target.substringBefore('?')
    val length = headers["content-length"]?.toLongOrNull() ?: 0

    fun query(name: String) = target.substringAfter('?', "").split('&').firstOrNull { it.startsWith("$name=") }
        ?.let { URLDecoder.decode(it.substringAfter('='), "UTF-8") }.orEmpty()

    fun copyBody(to: OutputStream) {
        val part = ByteArray(65_536)
        var left = length
        while (left > 0) {
            val n = body.read(part, 0, minOf(left, part.size.toLong()).toInt())
            if (n < 0) throw IOException("cut off")
            to.write(part, 0, n)
            left -= n
        }
    }

    fun text(): String {
        if (length > MOST_TEXT) throw IOException("too long")
        return java.io.ByteArrayOutputStream().also { copyBody(it) }.toString("UTF-8")
    }

    fun head(status: Int, headers: List<Pair<String, String>>) = out.write(
        ("HTTP/1.1 $status -\r\n" + headers.joinToString("") { "${it.first}: ${it.second}\r\n" } + "Connection: close\r\n\r\n").toByteArray(Charsets.ISO_8859_1)
    )

    fun send(status: Int, body: ByteArray, type: String, vararg more: Pair<String, String>) {
        head(status, listOf("Content-Type" to type, "Content-Length" to "${body.size}", "X-Content-Type-Options" to "nosniff", *more))
        if (method != "HEAD") out.write(body)
    }

    fun send(status: Int, text: String, type: String = "text/plain") =
        send(status, text.toByteArray(), "$type; charset=utf-8", "Cache-Control" to "no-store")

    fun json(text: String) = send(200, text, "application/json")

    fun stream(from: InputStream) { from.copyTo(out, 65_536) }

    /** A file, or the part of it that was asked for. Players ask for parts. */
    fun send(file: File, type: String, vararg more: Pair<String, String>) {
        val size = file.length()
        val asked = Regex("""bytes=(\d{1,18})-(\d{0,18})""").matchEntire(headers["range"].orEmpty())
        val from = asked?.groupValues?.get(1)?.toLong() ?: 0
        val to = asked?.groupValues?.get(2)?.toLongOrNull()?.coerceAtMost(size - 1) ?: (size - 1)
        if (asked != null && from > to) return head(416, listOf("Content-Range" to "bytes */$size", "Content-Length" to "0"))
        head(if (asked == null) 200 else 206, buildList {
            add("Content-Type" to type); add("Accept-Ranges" to "bytes"); add("Content-Length" to "${to - from + 1}")
            add("X-Content-Type-Options" to "nosniff"); addAll(more)
            if (asked != null) add("Content-Range" to "bytes $from-$to/$size")
        })
        if (method == "HEAD") return
        RandomAccessFile(file, "r").use { open ->
            open.seek(from)
            val part = ByteArray(65_536)
            var left = to - from + 1
            while (left > 0) {
                val n = open.read(part, 0, minOf(left, part.size.toLong()).toInt())
                if (n < 0) break
                out.write(part, 0, n)
                left -= n
            }
        }
    }

    companion object {
        private const val MOST_TEXT = 64L * 1024 * 1024

        /** Null if it isn't a request. */
        fun read(socket: Socket): Request? {
            val input = BufferedInputStream(socket.getInputStream())
            val first = line(input).split(' ')
            if (first.size != 3) return null
            val headers = HashMap<String, String>()
            while (true) {
                val header = line(input).ifEmpty { break }
                headers[header.substringBefore(':').trim().lowercase()] = header.substringAfter(':').trim()
                if (headers.size > 100) return null
            }
            return Request(first[0], first[1], headers, input, socket.getOutputStream())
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
    }
}
