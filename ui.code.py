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
main_kt = '''package com.prizm.studio
import android.Manifest
import android.content.*
import android.content.pm.PackageManager
import android.graphics.*
Используйте код с осторожностью.
import android.graphics.drawable.*
import android.net.Uri
import android.os.*
import android.provider.OpenableColumns
import android.view.Gravity
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
class MainActivity : AppCompatActivity() {
private var isDark = true
private var lang = "RU"
private var nits = 2000
private var videoUri: Uri? = null
private var fileName = ""
private lateinit var scroll: ScrollView
private lateinit var cardHeader: LinearLayout
private lateinit var cardMain: LinearLayout
private lateinit var cardSocial: LinearLayout
private lateinit var boxDrop: LinearLayout
private lateinit var boxYellow: LinearLayout
private lateinit var btnTheme: TextView
private lateinit var btnLang: TextView
private lateinit var btnTg: TextView
private lateinit var subTitle: TextView
private lateinit var badge: TextView
private lateinit var heroTitle: TextView
private lateinit var heroDesc: TextView
private lateinit var step1: TextView
private lateinit var dropTitle: TextView
private lateinit var dropSub: TextView
private lateinit var nitsTitle: TextView
private lateinit var btn1000: TextView
private lateinit var btn2000: TextView
private lateinit var btn3000: TextView
private lateinit var btn4000: TextView
private lateinit var patchInfo: TextView
private lateinit var btnRun: TextView
private lateinit var btnStop: TextView
private lateinit var bar: ProgressBar
private lateinit var status: TextView
private lateinit var note: TextView
private lateinit var socTitle: TextView
private lateinit var socDesc: TextView
private lateinit var btnTt: TextView
private lateinit var btnCh: TextView
private val picker = registerForActivityResult(ActivityResultContracts.GetContent()) { u ->
if (u != null) {
videoUri = u; fileName = "video.mp4"
contentResolver.query(u, null, null, null, null)?.use { c ->
val i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
if (i >= 0 && c.moveToFirst()) fileName = c.getString(i)
}
updateText()
}
}
private val perm = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}
private val rec = object : BroadcastReceiver() {
override fun onReceive(c: Context?, i: Intent?) {
val p = i?.getIntExtra("p", 0) ?: 0
bar.progress = p; status.text = "$p% • ${i?.getStringExtra("s") ?: ""}"
if (i?.getBooleanExtra("d", false) == true) btnStop.text = "Reset"
}
}
override fun onCreate(b: Bundle?) {
super.onCreate(b)
if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
perm.launch(Manifest.permission.POST_NOTIFICATIONS)
}
ui(); theme(); updateText()
}
override fun onResume() {
super.onResume()
if (Build.VERSION.SDK_INT >= 33) registerReceiver(rec, IntentFilter(VideoProcessService.BROADCAST), RECEIVER_NOT_EXPORTED)
else registerReceiver(rec, IntentFilter(VideoProcessService.BROADCAST))
}
override fun onPause() {
super.onPause()
try { unregisterReceiver(rec) } catch (_: Exception) {}
}
private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
private fun box(bg: Int, brd: Int, shd: Int, r: Int = 18, dash: Boolean = false) = LayerDrawable(arrayOf(
GradientDrawable().apply { setColor(shd); cornerRadius = dp(r).toFloat() },
GradientDrawable().apply { setColor(bg); cornerRadius = dp(r).toFloat(); if (dash) setStroke(dp(2), brd, dp(8).toFloat(), dp(5).toFloat()) else setStroke(dp(2), brd) }
)).apply { setLayerInset(0, dp(4), dp(5), 0, 0); setLayerInset(1, 0, 0, dp(4), dp(5)) }
private fun makeNitsBtn(valNits: Int, isLast: Boolean): TextView {
return TextView(this).apply {
text = "$valNits\nnits"; textSize = 12f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER
setPadding(dp(4), dp(10), dp(4), dp(11))
layoutParams = LinearLayout.LayoutParams(0, -2, 1f).apply { rightMargin = if (!isLast) dp(6) else 0 }
setOnClickListener { nits = valNits; theme(); updateText() }
}
}
private fun ui() {
scroll = ScrollView(this).apply { isFillViewport = true }
val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(20), dp(16), dp(28)) }
scroll.addView(root)
cardHeader = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; setPadding(dp(14), dp(12), dp(14), dp(14)) }
cardHeader.addView(ImageView(this).apply { setImageResource(R.drawable.prizm_logo); scaleType = ImageView.ScaleType.CENTER_CROP; layoutParams = LinearLayout.LayoutParams(dp(46), dp(46)).apply { rightMargin = dp(10) } })
val tc = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; layoutParams = LinearLayout.LayoutParams(0, -2, 1f) }
tc.addView(TextView(this).apply { text = "PRIZM"; textSize = 18f; setTypeface(Typeface.DEFAULT_BOLD, Typeface.ITALIC) })
subTitle = TextView(this).apply { text = "STUDIO\n4K HDR10+"; textSize = 11f; typeface = Typeface.DEFAULT_BOLD }.also { tc.addView(it) }
cardHeader.addView(tc)
btnTg = TextView(this).apply { text = "Telegram"; textSize = 12f; typeface = Typeface.DEFAULT_BOLD; setPadding(dp(12), dp(9), dp(12), dp(10)); setOnClickListener { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("TG_URL"))) } }.also { cardHeader.addView(it) }
btnTheme = TextView(this).apply { textSize = 15f; gravity = Gravity.CENTER; setPadding(dp(11), dp(8), dp(11), dp(9)); layoutParams = LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(6) }; setOnClickListener { isDark = !isDark; theme() } }.also { cardHeader.addView(it) }
btnLang = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(11), dp(9), dp(11), dp(10)); layoutParams = LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(6) }; setOnClickListener { lang = if (lang == "RU") "EN" else "RU"; updateText() } }.also { cardHeader.addView(it) }
root.addView(cardHeader, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })
cardMain = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(16), dp(16), dp(18)) }
badge = TextView(this).apply { textSize = 11f; typeface = Typeface.DEFAULT_BOLD; setPadding(dp(10), dp(4), dp(10), dp(4)) }.also { cardMain.addView(it, LinearLayout.LayoutParams(-2, -2)) }
heroTitle = TextView(this).apply { textSize = 24f; setTypeface(Typeface.DEFAULT_BOLD, Typeface.ITALIC); layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(8) } }.also { cardMain.addView(it) }
heroDesc = TextView(this).apply { textSize = 13f; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(4); bottomMargin = dp(14) } }.also { cardMain.addView(it) }
step1 = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) } }.also { cardMain.addView(it) }
boxDrop = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER; setPadding(dp(16), dp(22), dp(16), dp(22)); setOnClickListener { picker.launch("video/*") } }
dropTitle = TextView(this).apply { textSize = 16f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER }.also { boxDrop.addView(it) }
dropSub = TextView(this).apply { textSize = 12f; gravity = Gravity.CENTER; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6) } }.also { boxDrop.addView(it) }
cardMain.addView(boxDrop, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })
nitsTitle = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) } }.also { cardMain.addView(it) }
val nr = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; weightSum = 4f }
btn1000 = makeNitsBtn(1000, false).also { nr.addView(it) }
btn2000 = makeNitsBtn(2000, false).also { nr.addView(it) }
btn3000 = makeNitsBtn(3000, false).also { nr.addView(it) }
btn4000 = makeNitsBtn(4000, true).also { nr.addView(it) }
cardMain.addView(nr, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
patchInfo = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; setPadding(dp(12), dp(10), dp(12), dp(11)) }.also { cardMain.addView(it, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) }) }
val ar = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
btnRun = TextView(this).apply { textSize = 15f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(14), dp(14), dp(14), dp(15)); layoutParams = LinearLayout.LayoutParams(0, -2, 1f).apply { rightMargin = dp(8) }; setOnClickListener { runEng() } }.also { ar.addView(it) }
btnStop = TextView(this).apply {
textSize = 14f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(16), dp(14), dp(16), dp(15))
setOnClickListener {
if (VideoProcessService.isRunning) startService(Intent(this@MainActivity, VideoProcessService::class.java).setAction(VideoProcessService.ACTION_STOP).putExtra("lang", lang))
else { videoUri = null; fileName = ""; bar.progress = 0; updateText() }
}
}.also { ar.addView(it) }
cardMain.addView(ar, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100; layoutParams = LinearLayout.LayoutParams(-1, dp(14)).apply { bottomMargin = dp(8) } }.also { cardMain.addView(it) }
status = TextView(this).apply { textSize = 13f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) } }.also { cardMain.addView(it) }
note = TextView(this).apply { textSize = 11f }.also { cardMain.addView(it) }
root.addView(cardMain, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(16) })
cardSocial = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(16), dp(16), dp(18)) }
socTitle = TextView(this).apply { textSize = 13f; typeface = Typeface.DE
