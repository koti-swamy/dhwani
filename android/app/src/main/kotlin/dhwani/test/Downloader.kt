package dhwani.test

import android.content.Context
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.ReturnCode
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** yt-dlp (in Python), QuickJS and FFmpeg, all inside the app. */
class Downloader(private val context: Context) {
    private val songs = File(context.filesDir, "songs").apply { mkdirs() }
    private val work = File(context.cacheDir, "work").apply { mkdirs() }

    private val python: PyObject by lazy {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        val qjs = File(context.applicationInfo.nativeLibraryDir, "libqjs.so").path
        val updates = File(context.filesDir, "yt-dlp").apply { mkdirs() }
        Python.getInstance().getModule("downloader").also { it.callAttr("setup", qjs, work.path, updates.path) }
    }

    fun about() = JSONObject(python.callAttr("about").toString())
    fun log() = python.callAttr("log").toString()
    fun search(words: String) = python.callAttr("search", words).toString()
    fun update() = python.callAttr("update").toString()

    fun songs() = JSONArray(songs.listFiles { f -> f.extension == "m4a" }.orEmpty().sortedBy { it.lastModified() }.map {
        JSONObject().put("name", it.name).put("title", it.nameWithoutExtension).put("bytes", it.length())
    })

    fun file(name: String) = songs.listFiles().orEmpty().firstOrNull { it.name == name } // never a path from outside

    @Synchronized fun download(id: String): JSONObject {
        val got = JSONObject(python.callAttr("download", id, work.path).toString())
        val source = File(got.getString("path"))
        val title = got.getString("title").replace(Regex("""[<>:"/\\|?*\x00-\x1f]"""), " ").trim(' ', '.').take(100)
        val song = File(songs, "$title.m4a")
        // YouTube's file is in pieces: make a normal one, with its title inside. Opus would need to become AAC.
        val codec = if (source.extension == "m4a") arrayOf("-c:a", "copy") else arrayOf("-c:a", "aac", "-b:a", "160k")
        ffmpeg("-y", "-i", source.path, "-vn", *codec, "-metadata", "title=${got.getString("title")}", "-metadata", "artist=${got.getString("by")}",
            "-movflags", "+faststart", song.path)
        source.delete()
        val loudness = Regex("""I:\s+(-?[\d.]+) LUFS""").findAll(ffmpeg("-i", song.path, "-af", "ebur128", "-f", "null", "-")).lastOrNull()
        return got.put("name", song.name).put("bytes", song.length()).put("loudness", loudness?.groupValues?.get(1) ?: "?")
    }

    /** Three short songs that need no network: each plays its own notes. */
    fun makeTestSongs(): JSONArray {
        listOf(262 to "One", 330 to "Two", 392 to "Three").forEachIndexed { i, (note, name) ->
            ffmpeg("-y", "-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*$note*t)*exp(-3*mod(t,0.5))':d=45", "-c:a", "aac", "-metadata", "title=Test song $name",
                File(songs, "Test song ${i + 1} $name.m4a").path)
        }
        return songs()
    }

    private fun ffmpeg(vararg arguments: String): String {
        val done = FFmpegKit.executeWithArguments(arguments)
        check(ReturnCode.isSuccess(done.returnCode)) { "FFmpeg failed: " + done.allLogsAsString.takeLast(600) }
        return done.allLogsAsString
    }
}
