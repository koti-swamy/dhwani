package dhwani.app

import android.content.Context
import android.util.Base64
import java.io.ByteArrayInputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.TrustManagerFactory

/**
 * The Dhwani on the laptop. Its home certificate is trusted here only, and only if it has the fingerprint the user was given.
 * Every connection is then checked in the normal way: signature, dates and address.
 */
class HomeServer(context: Context) {
    private val folder = File(context.filesDir, "home").apply { mkdirs() }
    private val certificate = File(folder, "ca.der")
    private val addressFile = File(folder, "address")
    private val otherFile = File(folder, "other")

    /** Another laptop than before was connected, and the page has not yet forgotten the songs of the old one. */
    var isOther: Boolean
        get() = otherFile.isFile
        set(now) { if (now) otherFile.writeText("") else otherFile.delete() }

    @Volatile private var sockets: SSLSocketFactory? = null

    /** Like 192.168.1.20:8443, or null if no laptop is connected yet. */
    @Volatile var address: String? = null
        private set

    init {
        if (certificate.isFile && addressFile.isFile) use(read(certificate.readBytes()), addressFile.readText())
    }

    /** `mark` is the SHA-256 of the certificate, as in the laptop's QR code. */
    fun pair(host: String, httpPort: Int, httpsPort: Int, mark: String) {
        require(isHomeAddress(host)) { "This is not an address on a home network" }
        val expected = Base64.decode(mark, Base64.URL_SAFE)
        require(expected.size == 32) { "The code is not complete" }
        val found = read(fetchCertificate(host, httpPort))
        check(MessageDigest.isEqual(MessageDigest.getInstance("SHA-256").digest(found.encoded), expected)) {
            "This computer is not the one whose code you scanned, so it is not trusted."
        }
        check(found.basicConstraints >= 0) { "This certificate can't vouch for a server" }
        if (certificate.isFile && !certificate.readBytes().contentEquals(found.encoded)) isOther = true
        certificate.writeBytes(found.encoded)
        addressFile.writeText("$host:$httpsPort")
        use(found, "$host:$httpsPort")
    }

    fun open(pathAndQuery: String): HttpURLConnection {
        val to = address ?: error("No laptop is connected")
        return (URL("https://$to$pathAndQuery").openConnection() as HttpsURLConnection).apply {
            sslSocketFactory = sockets
            instanceFollowRedirects = false
            connectTimeout = 5_000
            readTimeout = 60_000
        }
    }

    private fun use(ca: X509Certificate, at: String) {
        val only = KeyStore.getInstance(KeyStore.getDefaultType()).apply { load(null); setCertificateEntry("dhwani", ca) }
        val trust = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(only) }
        sockets = SSLContext.getInstance("TLS").apply { init(null, trust.trustManagers, null) }.socketFactory
        address = at
    }

    private fun read(bytes: ByteArray) =
        CertificateFactory.getInstance("X.509").generateCertificate(ByteArrayInputStream(bytes)) as X509Certificate

    /** Over plain http: it is a public file, and the fingerprint tells whether it is the right one. */
    private fun fetchCertificate(host: String, port: Int): ByteArray = Socket().use { socket ->
        socket.connect(InetSocketAddress(host, port), 5_000)
        socket.soTimeout = 5_000
        socket.getOutputStream().write("GET /dhwani-ca.crt HTTP/1.0\r\nHost: $host:$port\r\n\r\n".toByteArray())
        val answer = ByteArray(32_768)
        var size = 0
        while (size < answer.size) {
            val n = socket.getInputStream().read(answer, size, answer.size - size)
            if (n < 0) break
            size += n
        }
        val text = String(answer, 0, size, Charsets.ISO_8859_1)
        check(text.substringBefore("\r\n").contains(" 200 ")) { "The laptop has no certificate to offer" }
        text.substringAfter("\r\n\r\n").toByteArray(Charsets.ISO_8859_1)
    }
}

/** An address that only exists inside a home: never a name, and never one on the internet. */
fun isHomeAddress(host: String) =
    Regex("""\d{1,3}(\.\d{1,3}){3}""").matches(host) && InetAddress.getByName(host).let { it.isSiteLocalAddress || it.isLoopbackAddress }
