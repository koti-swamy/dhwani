package dhwani.app

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.util.Log
import java.io.IOException

/** Hand the laptop's newer app to Android, which asks the user, and refuses it if it is not signed with the same key. */
fun installFromLaptop(context: Context, home: HomeServer) {
    val from = home.open("/dhwani.apk")
    try {
        if (from.responseCode != 200) throw IOException("The laptop has no Android app to offer")
        val installer = context.packageManager.packageInstaller
        installer.mySessions.forEach { installer.abandonSession(it.sessionId) }
        val id = installer.createSession(PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply { setAppPackageName(context.packageName) })
        installer.openSession(id).use { session ->
            session.openWrite("dhwani", 0, from.contentLengthLong).use { to -> from.inputStream.use { it.copyTo(to, 65_536) }; session.fsync(to) }
            val mutable = if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
            session.commit(PendingIntent.getBroadcast(context, id, Intent(context, InstallAnswer::class.java), PendingIntent.FLAG_UPDATE_CURRENT or mutable).intentSender)
        }
    } finally {
        from.disconnect()
    }
}

class InstallAnswer : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            // Clear: after "allow from this source", Android leaves its settings open, and the question would be hidden under them
            @Suppress("DEPRECATION") val ask = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
            context.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        } else if (status != PackageInstaller.STATUS_SUCCESS && status != PackageInstaller.STATUS_FAILURE_ABORTED) {
            Log.w("Dhwani", "update: $status ${intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}")
            (context.applicationContext as App).tell("problem", "text" to "Android did not install the update. If Dhwani came from somewhere else, remove it and install it again from your computer.")
        }
    }
}
