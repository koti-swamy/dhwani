package dhwani.app

import java.io.File
import java.io.InputStream
import java.net.URLDecoder
import java.net.URLEncoder

/**
 * Files kept under the address the page knows them by, such as /api/stream/12?v=3. They are ordinary files of this app, so Android
 * never clears them by itself, as it may do with what a browser saved.
 */
class Store(private val folder: File) {
    init {
        folder.mkdirs()
        folder.listFiles { f -> f.name.startsWith(PART) }?.forEach { it.delete() } // cut off when the app was closed
    }

    private fun place(address: String) = File(folder, URLEncoder.encode(address, "UTF-8")).also { require(address.length in 1..200) }

    fun find(address: String): File? = place(address).takeIf { it.isFile }
    fun addresses(): List<String> = files().sortedBy { it.lastModified() }.map { URLDecoder.decode(it.name, "UTF-8") }
    fun bytes() = files().sumOf { it.length() }
    fun remove(address: String) { place(address).delete() }
    fun clear() = files().forEach { it.delete() }

    /** It is there only once it is complete. */
    fun put(address: String, write: (java.io.OutputStream) -> Unit) {
        val to = place(address)
        val part = File.createTempFile(PART, null, folder)
        try {
            part.outputStream().use(write)
            check(part.renameTo(to)) { "The file could not be saved" }
        } finally {
            part.delete()
        }
    }

    fun put(address: String, from: InputStream) = put(address) { from.copyTo(it, 65_536) }

    private fun files() = folder.listFiles { f -> f.isFile && !f.name.startsWith(PART) }.orEmpty()

    companion object { private const val PART = ".part" }
}

/** What kind of file it is, from how it starts. */
fun kindOf(file: File): String {
    val start = ByteArray(12).also { bytes -> file.inputStream().use { it.read(bytes) } }
    val text = String(start, Charsets.ISO_8859_1)
    return when {
        text.startsWith("ID3") -> "audio/mpeg"
        text.startsWith("fLaC") -> "audio/flac"
        text.startsWith("OggS") -> "audio/ogg"
        text.startsWith("RIFF") && text.endsWith("WAVE") -> "audio/wav"
        text.startsWith("RIFF") && text.endsWith("WEBP") -> "image/webp"
        text.drop(4).startsWith("ftyp") -> "audio/mp4"
        text.startsWith("\u0089PNG") -> "image/png"
        text.startsWith("\u00FF\u00D8") -> "image/jpeg"
        else -> "audio/mpeg"
    }
}
