import pathlib

pathlib.Path("app/src/main/java/com/prizm/studio/Mp4HdrPatcher.kt").write_text('''package com.prizm.studio
import java.io.*
import java.nio.*
object Mp4HdrPatcher {
    fun buildColrBox(): ByteArray = ByteBuffer.allocate(19).order(ByteOrder.BIG_ENDIAN).apply {
        putInt(19); put("colr".toByteArray()); put("nclx".toByteArray()); putShort(9); putShort(16); putShort(9); put(0x80.toByte())
    }.array()
    fun buildMdcvBox(n: Int): ByteArray = ByteBuffer.allocate(32).order(ByteOrder.BIG_ENDIAN).apply {
        putInt(32); put("mdcv".toByteArray()); putShort(8500); putShort(39850.toShort()); putShort(6550); putShort(2300); putShort(35400.toShort()); putShort(14600); putShort(15635); putShort(16450); putInt(n * 10000); putInt(50)
    }.array()
    fun buildClliBox(n: Int): ByteArray = ByteBuffer.allocate(12).order(ByteOrder.BIG_ENDIAN).apply {
        putInt(12); put("clli".toByteArray()); putShort(n.toShort()); putShort((n / 4).coerceAtLeast(400).toShort())
    }.array()
    fun patch(file: File, nits: Int) {
        try {
            val b = file.readBytes(); var p = false
            for (i in 0 until b.size - 18) {
                if (b[i+4]==110.toByte() && b[i+5]==99.toByte() && b[i+6]==108.toByte() && b[i+7]==120.toByte()) {
                    ByteBuffer.wrap(b, i+8, 7).order(ByteOrder.BIG_ENDIAN).apply { putShort(9); putShort(16); putShort(9); put(0x80.toByte()) }
                    p = true
                }
            }
            if (p) file.writeBytes(b)
            RandomAccessFile(file, "rw").use { raf ->
                raf.seek(raf.length())
                val m = buildColrBox() + buildMdcvBox(nits) + buildClliBox(nits)
                raf.write(ByteBuffer.allocate(8).order(ByteOrder.BIG_ENDIAN).putInt(8 + m.size).put("free".toByteArray()).array())
                raf.write(m)
            }
        } catch (_: Exception) {}
    }
}''')

pathlib.Path("app/src/main/java/com/prizm/studio/VideoProcessService.kt").write_text('''package com.prizm.studio
import android.app.*
import android.content.*
import android.media.*
import android.net.Uri
import android.os.*
import android.provider.MediaStore
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import java.io.*
import java.nio.ByteBuffer
class VideoProcessService : Service() {
    companion object {
        const val ACTION_START = "START"
        const val ACTION_STOP = "STOP"
        const val BROADCAST = "com.prizm.studio.PROG"
        @Volatile var isRunning = false
    }
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private var job: Job? = null
    private var lock: PowerManager.WakeLock? = null
    override fun onBind(i: Intent?): IBinder? = null
    override fun onCreate() {
        super.onCreate()
        if (Build.VERSION.SDK_INT >= 26) (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(NotificationChannel("prizm", "PRIZM Render", NotificationManager.IMPORTANCE_LOW))
    }
    override fun onStartCommand(i: Intent?, f: Int, id: Int): Int {
        val lang = i?.getStringExtra("lang") ?: "RU"
        if (i?.action == ACTION_STOP) {
            job?.cancel(); isRunning = false; try { if (lock?.isHeld == true) lock?.release() } catch (_: Exception) {}
            send(0, if (lang == "RU") "Остановлено" else "Stopped", lang, true); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); return START_NOT_STICKY
        }
        if (i?.action == ACTION_START) {
            val uri = Uri.parse(i.getStringExtra("uri") ?: return START_NOT_STICKY)
            val nits = i.getIntExtra("nits", 2000)
            startForeground(1, notif(0, if (lang == "RU") "Старт 4K 60FPS HDR10+..." else "Starting 4K 60FPS HDR10+...", lang, false))
            runWork(uri, nits, lang)
        }
        return START_NOT_STICKY
    }
    private fun runWork(uri: Uri, nits: Int, lang: String) {
        job?.cancel(); isRunning = true
        lock = (getSystemService(POWER_SERVICE) as PowerManager).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Prizm::Lock").apply { acquire(300000L) }
        job = scope.launch {
            val inp = File(cacheDir, "in.mp4")
            val out = File(cacheDir, "PRIZM_4K60_HDR10_${nits}nits_${System.currentTimeMillis()}.mp4")
            try {
                send(5, if (lang == "RU") "Чтение видео..." else "Reading video...", lang, false)
                contentResolver.openInputStream(uri)?.use { s -> FileOutputStream(inp).use { s.copyTo(it) } }
                val ret = MediaMetadataRetriever().apply { setDataSource(inp.absolutePath) }
                val dur = (ret.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 10000L) * 1000L
                ret.release()
                val ext = MediaExtractor().apply { setDataSource(inp.absolutePath) }
                val mux = MediaMuxer(out.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
                val map = HashMap<Int, Int>()
                for (t in 0 until ext.trackCount) {
                    val fmt = ext.getTrackFormat(t)
                    val m = fmt.getString(MediaFormat.KEY_MIME) ?: ""
                    if (m.startsWith("video/")) {
                        fmt.setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT2020)
                        fmt.setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_ST2084)
                        fmt.setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_FULL)
                        fmt.setInteger(MediaFormat.KEY_FRAME_RATE, 60)
                        if (Build.VERSION.SDK_INT >= 24) fmt.setByteBuffer(MediaFormat.KEY_HDR_STATIC_INFO, ByteBuffer.wrap(Mp4HdrPatcher.buildMdcvBox(nits).drop(8).toByteArray() + Mp4HdrPatcher.buildClliBox(nits).drop(8).toByteArray()))
                        map[t] = mux.addTrack(fmt)
                    } else if (m.startsWith("audio/")) map[t] = mux.addTrack(fmt)
                }
                mux.start()
                val buf = ByteBuffer.allocate(2097152); val inf = MediaCodec.BufferInfo(); var last = 15
                for ((s, d) in map) {
                    if (!isActive) break
                    ext.selectTrack(s)
                    while (isActive) {
                        val sz = ext.readSampleData(buf, 0); if (sz < 0) break
                        inf.set(0, sz, ext.sampleTime, ext.sampleFlags); mux.writeSampleData(d, buf, inf)
                        val p = (15 + (ext.sampleTime.toDouble() / dur.coerceAtLeast(1L)) * 70.0).toInt().coerceIn(15, 85)
                        if (p - last >= 4) { last = p; send(p, if (lang == "RU") "Обработка 4K 60FPS HDR10+ ($nits нит): $p%" else "Processing 4K 60FPS HDR10+ ($nits nits): $p%", lang, false) }
                        ext.advance()
                    }
                    ext.unselectTrack(s)
                }
                mux.stop(); mux.release(); ext.release()
                if (!isActive) { out.delete(); return@launch }
                send(90, if (lang == "RU") "Патч TikTok PC HDR10+..." else "Patching TikTok PC HDR10+...", lang, false)
                Mp4HdrPatcher.patch(out, nits)
                val cv = ContentValues().apply {
                    put(MediaStore.Video.Media.DISPLAY_NAME, out.name); put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
                    if (Build.VERSION.SDK_INT >= 29) { put(MediaStore.Video.Media.RELATIVE_PATH, Environment.DIRECTORY_MOVIES + "/PRIZM_STUDIO"); put(MediaStore.Video.Media.IS_PENDING, 1) }
                }
                val u = contentResolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, cv)
                if (u != null) {
                    contentResolver.openOutputStream(u)?.use { o -> FileInputStream(out).use { it.copyTo(o) } }
                    if (Build.VERSION.SDK_INT >= 29) { cv.clear(); cv.put(MediaStore.Video.Media.IS_PENDING, 0); contentResolver.update(u, cv, null, null) }
                }
                inp.delete(); out.delete(); isRunning = false
                send(100, if (lang == "RU") "Готово! Сохранено в Movies/PRIZM_STUDIO" else "Done! Saved to Movies/PRIZM_STUDIO", lang, true)
                try { if (lock?.isHeld == true) lock?.release() } catch (_: Exception) {}
                stopForeground(STOP_FOREGROUND_DETACH); stopSelf()
            } catch (_: Exception) {
                inp.delete(); out.delete(); isRunning = false
                send(0, if (lang == "RU") "Остановлено / Ошибка" else "Stopped / Error", lang, true)
                try { if (lock?.isHeld == true) lock?.release() } catch (_: Exception) {}
                stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
            }
        }
    }
    private fun send(p: Int, s: String, lang: String, done: Boolean) {
        (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(1, notif(p, s, lang, done))
        sendBroadcast(Intent(BROADCAST).setPackage(packageName).putExtra("p", p).putExtra("s", s).putExtra("d", done))
    }
    private fun notif(p: Int, s: String, lang: String, done: Boolean): Notification {
        val op = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val st = PendingIntent.getService(this, 1, Intent(this, VideoProcessService::class.java).setAction(ACTION_STOP).putExtra("lang", lang), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, "prizm").setSmallIcon(R.drawable.prizm_logo).setContentTitle("PRIZM STUDIO • 4K 60FPS HDR10+").setContentText("$p% — $s").setContentIntent(op).setOnlyAlertOnce(true).setOngoing(!done).apply {
            if (!done) { setProgress(100, p, false); addAction(android.R.drawable.ic_media_pause, if (lang == "RU") "СТОП" else "STOP", st) }
        }.build()
    }
}''')

pathlib.Path("app/src/main/java/com/prizm/studio/MainActivity.kt").write_text('''package com.prizm.studio
import android.Manifest
import android.content.*
est
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with:
          java-version: '17'
          distribution: 'temurin'
      - name: Generate and Build APK
        run: |
          python3 setup.py
          python3 ui_code.py
          LOGO=$(ls file_* *.png *.jpg *.jpeg 2>/dev/null | head -n 1)
          [ -n "$LOGO" ] && cp "$LOGO" app/src/main/res/drawable/prizm_logo.png
          gradle wrapper --gradle-version 8.4
          chmod +x gradlew
          ./gradlew assembleDebug
      - uses: actions/upload-artifact@v4
        with:
          name: PRIZM-STUDIO-APK
          path: app/build/outputs/apk/debug/app-debug.apk
