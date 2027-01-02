package dhwani.app

import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMuxer
import android.os.Build
import java.io.File
import java.nio.ByteBuffer

/**
 * YouTube sends the sound in many small pieces, which some players can't wind through. This writes the same sound, unchanged, as an
 * ordinary file. Android can do that by itself, so the app needs no FFmpeg. Returns the ending of the new file's name.
 */
fun remux(from: File, to: File): String {
    val extractor = MediaExtractor()
    try {
        extractor.setDataSource(from.path)
        val track = (0 until extractor.trackCount).firstOrNull { extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME).orEmpty().startsWith("audio/") }
            ?: error("The download has no sound")
        val format = extractor.getTrackFormat(track)
        val kind = when (format.getString(MediaFormat.KEY_MIME)) {
            MediaFormat.MIMETYPE_AUDIO_AAC -> MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4
            MediaFormat.MIMETYPE_AUDIO_OPUS -> if (Build.VERSION.SDK_INT >= 29) MediaMuxer.OutputFormat.MUXER_OUTPUT_OGG else error("This phone can't save this kind of sound")
            else -> error("This phone can't save this kind of sound")
        }
        extractor.selectTrack(track)
        val muxer = MediaMuxer(to.path, kind)
        try {
            val out = muxer.addTrack(format)
            muxer.start()
            val size = if (format.containsKey(MediaFormat.KEY_MAX_INPUT_SIZE)) format.getInteger(MediaFormat.KEY_MAX_INPUT_SIZE) else 0
            val buffer = ByteBuffer.allocate(maxOf(size, 256 * 1024))
            val about = MediaCodec.BufferInfo()
            while (true) {
                val n = extractor.readSampleData(buffer, 0)
                if (n < 0) break
                about.set(0, n, extractor.sampleTime, MediaCodec.BUFFER_FLAG_KEY_FRAME)
                muxer.writeSampleData(out, buffer, about)
                extractor.advance()
            }
            muxer.stop()
        } finally {
            muxer.release()
        }
        return if (kind == MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4) "m4a" else "opus"
    } finally {
        extractor.release()
    }
}
