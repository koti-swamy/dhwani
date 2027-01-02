package dhwani.test

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.net.wifi.WifiManager
import android.os.Build
import android.os.PowerManager
import android.util.Log
import org.json.JSONObject

/** Keeps the app alive while the page plays, and shows the page's song on the lock screen. The sound itself comes from the page. */
class PlayerService : Service() {
    private lateinit var session: MediaSession
    private lateinit var awake: PowerManager.WakeLock
    private lateinit var wifi: WifiManager.WifiLock

    override fun onBind(intent: Intent?) = null

    override fun onCreate() {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "Player", NotificationManager.IMPORTANCE_LOW)
        )
        awake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "dhwani:player").apply { setReferenceCounted(false) }
        @Suppress("DEPRECATION") // the newer kind only works while the screen is on
        wifi = (applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager)
            .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "dhwani:player").apply { setReferenceCounted(false) }
        session = MediaSession(this, "Dhwani").apply {
            setCallback(object : MediaSession.Callback() {
                override fun onPlay() = ask("play")
                override fun onPause() = ask("pause")
                override fun onSkipToNext() = ask("next")
                override fun onSkipToPrevious() = ask("previous")
                override fun onSeekTo(pos: Long) = ask("seek", pos / 1000.0)
            })
            isActive = true
        }
    }

    private fun ask(what: String, at: Double = 0.0) {
        Log.i("Dhwani", "lock screen: $what")
        (application as App).toPage?.invoke(JSONObject().put("do", what).put("at", at).toString())
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val now = JSONObject(intent?.getStringExtra("now") ?: "{}")
        val playing = now.optBoolean("playing")
        Log.i("Dhwani", "page: $now")
        session.setMetadata(
            MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_TITLE, now.optString("title"))
                .putString(MediaMetadata.METADATA_KEY_ARTIST, now.optString("artist"))
                .putLong(MediaMetadata.METADATA_KEY_DURATION, (now.optDouble("duration", 0.0) * 1000).toLong())
                .build()
        )
        session.setPlaybackState(
            PlaybackState.Builder()
                .setActions(
                    PlaybackState.ACTION_PLAY or PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_PLAY_PAUSE or
                        PlaybackState.ACTION_SKIP_TO_NEXT or PlaybackState.ACTION_SKIP_TO_PREVIOUS or PlaybackState.ACTION_SEEK_TO
                )
                .setState(if (playing) PlaybackState.STATE_PLAYING else PlaybackState.STATE_PAUSED, (now.optDouble("at", 0.0) * 1000).toLong(), 1f)
                .build()
        )
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val notice = Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.note)
            .setContentTitle(now.optString("title"))
            .setContentText(now.optString("artist"))
            .setContentIntent(open)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setStyle(Notification.MediaStyle().setMediaSession(session.sessionToken))
            .build()
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, notice, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK) else startForeground(1, notice)
        // It stays a foreground service while paused, so that play on the lock screen always finds it
        if (playing) { awake.acquire(3 * 60 * 60 * 1000L); wifi.acquire() } else { awake.release(); wifi.release() }
        return START_NOT_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) = stopSelf() // swiped away: the page is gone too

    override fun onDestroy() {
        awake.release()
        wifi.release()
        session.release()
    }

    companion object {
        private const val CHANNEL = "player"
    }
}
