package dhwani.app

import android.content.Context
import android.util.Log
import com.chaquo.python.PyException
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.net.URL
import kotlin.concurrent.thread

/** yt-dlp (in Python) and QuickJS, inside the app. Python starts when it is first needed. */
class Downloader(private val context: Context) {
    private val work = File(context.cacheDir, "work").apply { deleteRecursively(); mkdirs() }
    private val memory = context.getSharedPreferences("downloader", Context.MODE_PRIVATE)

    private val python: PyObject by lazy {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        val qjs = File(context.applicationInfo.nativeLibraryDir, "libqjs.so").path
        val updates = File(context.filesDir, "yt-dlp").apply { mkdirs() }
        Python.getInstance().getModule("downloader").also { it.callAttr("setup", qjs, work.path, updates.path) }
    }

    private fun <T> plainly(run: () -> T): T = try { run() } catch (e: PyException) {
        Log.w("Dhwani", "downloader", e)
        throw IllegalStateException(python.callAttr("plain", e.message.orEmpty()).toString())
    }

    fun about() = python.callAttr("about").toString()
    fun log() = python.callAttr("log").toString()
    fun progress() = python.callAttr("progress").toInt()
    fun search(words: String): String = plainly { python.callAttr("search", words).toString() }

    /** Fetch a video's sound. `file` and `cover` then give it out. */
    @Synchronized fun download(id: String): String {
        work.listFiles { f -> f.isFile }?.forEach { it.delete() }
        val got = JSONObject(
            try { python.callAttr("download", id, work.path).toString() } catch (first: PyException) {
                // YouTube changes often. A newer yt-dlp usually knows about it
                if (!python.callAttr("may_be_old", first.message.orEmpty()).toBoolean() || !update()) plainly { throw first }
                plainly { python.callAttr("download", id, work.path).toString() }
            }
        )
        val source = File(got.getString("path"))
        val song = File(work, "song")
        val kind = remux(source, song)
        source.delete()
        try {
            URL("https://i.ytimg.com/vi/$id/hqdefault.jpg").openConnection().apply { connectTimeout = 8_000; readTimeout = 8_000 }
                .getInputStream().use { from -> File(work, "cover").outputStream().use { from.copyTo(it) } }
        } catch (e: java.io.IOException) {
            Log.i("Dhwani", "no cover: $e")
        }
        thread { if (System.currentTimeMillis() - memory.getLong("checked", 0) > DAY) update() }
        return got.put("ending", kind).put("size", song.length()).apply { remove("path") }.toString()
    }

    fun file() = File(work, "song").takeIf { it.isFile }
    fun cover() = File(work, "cover").takeIf { it.isFile && it.length() > 0 }

    /** True if there is a newer one now. It is used at once. */
    @Synchronized fun update(): Boolean = try {
        python.callAttr("update").toBoolean().also { memory.edit().putLong("checked", System.currentTimeMillis()).apply() }
    } catch (e: PyException) {
        Log.w("Dhwani", "yt-dlp could not be updated", e)
        false
    }

    companion object { private const val DAY = 24 * 60 * 60 * 1000L }
}
