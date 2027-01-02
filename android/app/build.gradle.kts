import java.net.URI
import java.security.MessageDigest

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// Phones need arm64 only. Add -Pemulator to also run on the emulator of a PC.
val abis = if (project.hasProperty("emulator")) listOf("arm64-v8a", "x86_64") else listOf("arm64-v8a")
val oldestAndroid = 26

android {
    namespace = "dhwani.test"
    compileSdk = 36
    ndkVersion = "27.1.12297006"

    defaultConfig {
        applicationId = "dhwani.test"
        minSdk = oldestAndroid
        targetSdk = 36
        versionCode = 1
        versionName = "0.1-test"
        ndk { abiFilters += abis }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging {
        // Android only lets an app run programs that were unpacked with it at install: QuickJS is one
        jniLibs.useLegacyPackaging = true
    }
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

chaquopy {
    defaultConfig {
        version = "3.13"
        pip {
            // One version behind on purpose: the test updates it inside the app.
            // Without the "default" extras: they bring Mutagen, which is GPL.
            install("yt-dlp==2026.11.23")
            install("yt-dlp-ejs==0.8.0") // exactly the version this yt-dlp asks for, or it solves nothing
        }
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.14.0")
    implementation("dev.ffmpegkit-maintained:ffmpeg-kit-min:8.1.9")
}

// --- QuickJS, the JavaScript runtime yt-dlp needs for YouTube, compiled from its source ---

abstract class BuildQuickJs : DefaultTask() {
    @get:Input abstract val version: Property<String>
    @get:Input abstract val sha256: Property<String>
    @get:Input abstract val targets: MapProperty<String, String>
    @get:Internal abstract val ndk: DirectoryProperty
    @get:OutputDirectory abstract val out: DirectoryProperty
    @get:Inject abstract val run: ExecOperations
    @get:Inject abstract val files: FileSystemOperations
    @get:Inject abstract val archives: ArchiveOperations

    @TaskAction
    fun build() {
        val archive = temporaryDir.resolve("quickjs-${version.get()}.tar.gz")
        fun hash() = MessageDigest.getInstance("SHA-256").digest(archive.readBytes()).joinToString("") { "%02x".format(it) }
        if (!archive.exists() || hash() != sha256.get()) {
            URI("https://github.com/quickjs-ng/quickjs/archive/refs/tags/v${version.get()}.tar.gz").toURL()
                .openStream().use { from -> archive.outputStream().use { from.copyTo(it) } }
            check(hash() == sha256.get()) { "The QuickJS source is not the expected file" }
        }
        files.sync { from(archives.tarTree(archive)); into(temporaryDir.resolve("src")) }
        val src = temporaryDir.resolve("src/quickjs-${version.get()}")
        val host = ndk.get().asFile.resolve("toolchains/llvm/prebuilt").listFiles()!!.first { it.isDirectory }
        val clang = host.resolve("bin").let { bin -> bin.resolve("clang.exe").takeIf { it.exists() } ?: bin.resolve("clang") }
        targets.get().forEach { (abi, target) ->
            val folder = out.get().dir(abi).asFile.apply { mkdirs() }
            run.exec {
                workingDir = src
                commandLine(
                    clang.path, "--target=$target", "-O2", "-s", "-fPIE", "-pie", "-std=gnu11", "-funsigned-char", "-w",
                    "-D_GNU_SOURCE", "-DQJS_BUILD_LIBC", "-DNDEBUG", "-Wl,-z,max-page-size=16384",
                    "qjs.c", "gen/repl.c", "gen/standalone.c", "quickjs.c", "quickjs-libc.c", "libregexp.c", "libunicode.c", "dtoa.c",
                    "-lm", "-ldl", "-o", folder.resolve("libqjs.so").path, // only files with such a name are unpacked
                )
            }
        }
    }
}

val buildQuickJs = tasks.register<BuildQuickJs>("buildQuickJs") {
    version.set("0.19.0")
    sha256.set("99e20b45dc75293abad3a795957de1a5302e16bdbc707c93550aaf20c9891baf")
    targets.set(abis.associateWith { (if (it == "x86_64") "x86_64" else "aarch64") + "-linux-android$oldestAndroid" })
    ndk.set(androidComponents.sdkComponents.ndkDirectory)
}
androidComponents.onVariants { it.sources.jniLibs?.addGeneratedSourceDirectory(buildQuickJs, BuildQuickJs::out) }
