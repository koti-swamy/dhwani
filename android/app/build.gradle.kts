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

// The app and the Dhwani on the computer come from the same release and have the same version
val dhwani: File = rootProject.projectDir.parentFile
// (-PtestVersion=9.9.9 makes a newer one, to try an update)
val dhwaniVersion = project.findProperty("testVersion") as String? ?: Regex("""VERSION = "(\d+\.\d+\.\d+)"""").find(dhwani.resolve("backend/updates.py").readText())!!.groupValues[1]

android {
    namespace = "dhwani.app"
    compileSdk = 36
    ndkVersion = "27.1.12297006"

    defaultConfig {
        applicationId = "io.github.kotiswamy.dhwani" // never change it: phones would take it for another app
        minSdk = oldestAndroid
        targetSdk = 36
        versionCode = dhwaniVersion.split('.').fold(0) { all, part -> all * 1000 + part.toInt() }
        versionName = dhwaniVersion
        ndk { abiFilters += abis }
    }
    // Only the release workflow has the key. Without it, a release build comes out unsigned and can't be installed
    val key = System.getenv("DHWANI_KEYSTORE")?.takeIf { it.isNotEmpty() }
    if (key != null) signingConfigs.create("release") {
        storeFile = file(key)
        storePassword = System.getenv("DHWANI_KEYSTORE_PASSWORD")
        keyAlias = "dhwani"
        keyPassword = System.getenv("DHWANI_KEYSTORE_PASSWORD")
    }
    buildTypes {
        release { manifestPlaceholders["label"] = "@string/app_name"; if (key != null) signingConfig = signingConfigs.getByName("release") }
        debug { applicationIdSuffix = ".debug"; manifestPlaceholders["label"] = "Dhwani debug" }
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
            // The app fetches newer ones by itself. Without the "default" extras: they bring Mutagen, which is GPL.
            install("yt-dlp==2026.12.12")
            install("yt-dlp-ejs==0.9.0") // exactly the version this yt-dlp asks for, or it solves nothing
        }
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.14.0")
}

// --- Dhwani's own pages, built for the app and packed into it ---

abstract class BuildPages : DefaultTask() {
    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE) abstract val sources: ConfigurableFileCollection
    @get:Internal abstract val frontend: DirectoryProperty
    @get:InputDirectory @get:PathSensitive(PathSensitivity.RELATIVE) abstract val scenes: DirectoryProperty
    @get:InputDirectory @get:PathSensitive(PathSensitivity.RELATIVE) abstract val licences: DirectoryProperty
    @get:OutputDirectory abstract val out: DirectoryProperty
    @get:Inject abstract val run: ExecOperations

    @TaskAction
    fun build() {
        val npx = if (System.getProperty("os.name").startsWith("Windows")) listOf("cmd", "/c", "npx") else listOf("npx")
        run.exec {
            workingDir = frontend.get().asFile
            commandLine(npx + listOf("vite", "build", "--mode", "android", "--emptyOutDir", "--outDir", out.get().dir("web").asFile.path))
        }
        val web = out.get().dir("web").asFile
        scenes.get().asFile.copyRecursively(web.resolve("scenes"), overwrite = true)
        // Dhwani's own licence, those of the packages in its pages, and those of what only the app has
        val modules = frontend.get().asFile.resolve("node_modules")
        val texts = listOf("Dhwani" to frontend.get().asFile.resolveSibling("LICENSE")) +
            listOf("react", "react-dom", "scheduler", "lucide-react").map { it to modules.resolve("$it/LICENSE") } +
            licences.get().asFile.listFiles()!!.sorted().map { it.nameWithoutExtension to it }
        web.resolve("licences.txt").writeText(texts.joinToString("\n\n\n") { (name, file) -> "===== $name =====\n\n${file.readText().trim()}" })
    }
}

val buildPages = tasks.register<BuildPages>("buildPages") {
    frontend.set(dhwani.resolve("frontend"))
    scenes.set(dhwani.resolve("covers/scenes"))
    licences.set(rootProject.file("licences"))
    sources.from(listOf("src", "public", "index.html", "package-lock.json", "vite.config.ts", "tailwind.config.js", "postcss.config.js").map { dhwani.resolve("frontend/$it") })
}
androidComponents.onVariants { it.sources.assets?.addGeneratedSourceDirectory(buildPages, BuildPages::out) }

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
