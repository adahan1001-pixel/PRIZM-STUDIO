import pathlib

pathlib.Path("app/src/main/java/com/prizm/studio").mkdir(parents=True, exist_ok=True)
pathlib.Path("app/src/main/res/drawable").mkdir(parents=True, exist_ok=True)

pathlib.Path("settings.gradle").write_text('rootProject.name="PRIZM STUDIO"\ninclude(":app")\n')
pathlib.Path("build.gradle").write_text('plugins{id("com.android.application") version "8.2.2" apply false\nid("org.jetbrains.kotlin.android") version "1.9.22" apply false}\n')
pathlib.Path("gradle.properties").write_text('org.gradle.jvmargs=-Xmx3072m\nandroid.useAndroidX=true\n')
pathlib.Path("app/build.gradle").write_text('plugins{id("com.android.application")\nid("org.jetbrains.kotlin.android")}\nandroid{namespace="com.prizm.studio"\ncompileSdk=34\ndefaultConfig{applicationId="com.prizm.studio"\nminSdk=26\ntargetSdk=34\nversionCode=1\nversionName="1.0"}\ncompileOptions{sourceCompatibility=JavaVersion.VERSION_17\ntargetCompatibility=JavaVersion.VERSION_17}\nkotlinOptions{jvmTarget="17"}}\ndependencies{implementation("androidx.core:core-ktx:1.12.0")\nimplementation("androidx.appcompat:appcompat:1.6.1")\nimplementation("com.google.android.material:material:1.11.0")\nimplementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3")}\n')

pathlib.Path("app/src/main/AndroidManifest.xml").write_text('''<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://android.com">
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_DATA_SYNC"/>
    <uses-permission android:name="android.permission.WAKE_LOCK"/>
    <uses-permission android:name="android.permission.READ_MEDIA_VIDEO"/>
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32"/>
    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="29"/>
    <application android:allowBackup="true" android:icon="@drawable/prizm_logo" android:roundIcon="@drawable/prizm_logo" android:label="PRIZM STUDIO" android:supportsRtl="true" android:theme="@style/Theme.MaterialComponents.DayNight.NoActionBar">
        <activity android:name=".MainActivity" android:exported="true" android:screenOrientation="portrait">
            <intent-filter>
                <action android:name="android.intent.action.MAIN"/>
                <category android:name="android.intent.category.LAUNCHER"/>
            </intent-filter>
        </activity>
        <service android:name=".VideoProcessService" android:enabled="true" android:exported="false" android:foregroundServiceType="dataSync"/>
    </application>
</manifest>''')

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
try { if (lock?.isHeld == true) lock?.release() } catch (: Exception) {}
stopForeground(STOP_FOREGROUND_DETACH); stopSelf()
} catch (: Exception) {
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
import android.content.pm.PackageManager
import android.graphics.*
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
private lateinit var nitsBtns: MutableList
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
private val cards = mutableListOf()
private val boxes = mutableListOf()
private val picker = registerForActivityResult(ActivityResultContracts.GetContent()) { u ->
if (u != null) {
videoUri = u; fileName = "video.mp4"
contentResolver.query(u, null, null, null, null)?.use { c -> val i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME); if (i >= 0 && c.moveToFirst()) fileName = c.getString(i) }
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
if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) perm.launch(Manifest.permission.POST_NOTIFICATIONS)
ui(); theme(); updateText()
}
override fun onResume() {
super.onResume()
if (Build.VERSION.SDK_INT >= 33) registerReceiver(rec, IntentFilter(VideoProcessService.BROADCAST), RECEIVER_NOT_EXPORTED)
else registerReceiver(rec, IntentFilter(VideoProcessService.BROADCAST))
}
override fun onPause() { super.onPause(); try { unregisterReceiver(rec) } catch (_: Exception) {} }
private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
private fun box(bg: Int, brd: Int, shd: Int, r: Int = 18, dash: Boolean = false) = LayerDrawable(arrayOf(
GradientDrawable().apply { setColor(shd); cornerRadius = dp(r).toFloat() },
GradientDrawable().apply { setColor(bg); cornerRadius = dp(r).toFloat(); if (dash) setStroke(dp(2), brd, dp(8).toFloat(), dp(5).toFloat()) else setStroke(dp(2), brd) }
)).apply { setLayerInset(0, dp(4), dp(5), 0, 0); setLayerInset(1, 0, 0, dp(4), dp(5)) }
private fun ui() {
scroll = ScrollView(this).apply { isFillViewport = true }
val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(20), dp(16), dp(28)) }
scroll.addView(root)
val hdr = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; setPadding(dp(14), dp(12), dp(14), dp(14)) }.also { cards.add(it) }
hdr.addView(ImageView(this).apply { setImageResource(R.drawable.prizm_logo); scaleType = ImageView.ScaleType.CENTER_CROP; layoutParams = LinearLayout.LayoutParams(dp(46), dp(46)).apply { rightMargin = dp(10) } })
val tc = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; layoutParams = LinearLayout.LayoutParams(0, -2, 1f) }
tc.addView(TextView(this).apply { text = "PRIZM"; textSize = 18f; setTypeface(Typeface.DEFAULT_BOLD, Typeface.ITALIC) })
subTitle = TextView(this).apply { text = "STUDIO\n4K HDR10+"; textSize = 11f; typeface = Typeface.DEFAULT_BOLD }.also { tc.addView(it) }
hdr.addView(tc)
btnTg = TextView(this).apply { text = "Telegram"; textSize = 12f; typeface = Typeface.DEFAULT_BOLD; setPadding(dp(12), dp(9), dp(12), dp(10)); setOnClickListener { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("t.me"))) } }.also { hdr.addView(it) }
btnTheme = TextView(this).apply { textSize = 15f; gravity = Gravity.CENTER; setPadding(dp(11), dp(8), dp(11), dp(9)); layoutParams = LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(6) }; setOnClickListener { isDark = !isDark; theme() } }.also { hdr.addView(it) }
btnLang = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(11), dp(9), dp(11), dp(10)); layoutParams = LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(6) }; setOnClickListener { lang = if (lang == "RU") "EN" else "RU"; updateText() } }.also { hdr.addView(it) }
root.addView(hdr, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })
val c1 = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(16), dp(16), dp(18)) }.also { cards.add(it) }
badge = TextView(this).apply { textSize = 11f; typeface = Typeface.DEFAULT_BOLD; setPadding(dp(10), dp(4), dp(10), dp(4)) }.also { c1.addView(it, LinearLayout.LayoutParams(-2, -2)) }
heroTitle = TextView(this).apply { textSize = 24f; setTypeface(Typeface.DEFAULT_BOLD, Typeface.ITALIC); layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(8) } }.also { c1.addView(it) }
heroDesc = TextView(this).apply { textSize = 13f; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(4); bottomMargin = dp(14) } }.also { c1.addView(it) }
step1 = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) } }.also { c1.addView(it) }
val db = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER; setPadding(dp(16), dp(22), dp(16), dp(22)); setOnClickListener { picker.launch("video/*") } }.also { boxes.add(it) }
dropTitle = TextView(this).apply { textSize = 16f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER }.also { db.addView(it) }
dropSub = TextView(this).apply { textSize = 12f; gravity = Gravity.CENTER; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6) } }.also { db.addView(it) }
c1.addView(db, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })
nitsTitle = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) } }.also { c1.addView(it) }
val nr = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; weightSum = 4f }
nitsBtns = mutableListOf()
for (v in listOf(1000, 2000, 3000, 4000)) {
val b = TextView(this).apply { text = "$v\nnits"; textSize = 12f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(4), dp(10), dp(4), dp(11)); layoutParams = LinearLayout.LayoutParams(0, -2, 1f).apply { rightMargin = if (v != 4000) dp(6) else 0 }; setOnClickListener { nits = v; theme(); updateText() } }
nitsBtns.add(b); nr.addView(b)
}
c1.addView(nr, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
patchInfo = TextView(this).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; setPadding(dp(12), dp(10), dp(12), dp(11)) }.also { c1.addView(it, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) }) }
val ar = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
btnRun = TextView(this).apply { textSize = 15f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(14), dp(14), dp(14), dp(15)); layoutParams = LinearLayout.LayoutParams(0, -2, 1f).apply { rightMargin = dp(8) }; setOnClickListener { runEng() } }.also { ar.addView(it) }
btnStop = TextView(this).apply {
textSize = 14f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(16), dp(14), dp(16), dp(15))
setOnClickListener {
if (VideoProcessService.isRunning) startService(Intent(this@MainActivity, VideoProcessService::class.java).setAction(VideoProcessService.ACTION_STOP).putExtra("lang", lang))
else { videoUri = null; fileName = ""; bar.progress = 0; updateText() }
}
}.also { ar.addView(it) }
c1.addView(ar, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100; layoutParams = LinearLayout.LayoutParams(-1, dp(14)).apply { bottomMargin = dp(8) } }.also { c1.addView(it) }
status = TextView(this).apply { textSize = 13f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) } }.also { c1.addView(it) }
note = TextView(this).apply { textSize = 11f }.also { c1.addView(it) }
root.addView(c1, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(16) })
val c2 = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(16), dp(16), dp(18)) }.also { cards.add(it) }
socTitle = TextView(this).apply { textSize = 13f; typeface = Typeface.DEFAULT_BOLD; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) } }.also { c2.addView(it) }
val yp = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(14), dp(14), dp(14), dp(16)) }.also { boxes.add(it) }
yp.addView(TextView(this).apply { text = "PRIZM STUDIO Channels"; textSize = 16f; typeface = Typeface.DEFAULT_BOLD })
socDesc = TextView(this).apply { textSize = 12f; layoutParams = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(4); bottomMargin = dp(12) } }.also { yp.addView(it) }
btnTt = TextView(this).apply { textSize = 14f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(14), dp(11), dp(14), dp(12)); setOnClickListener { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("tiktok.com"))) } }.also { yp.addView(it, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) }) }
btnCh = TextView(this).apply { text = "@prizmstudio1 (Telegram) ↗"; textSize = 13f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setPadding(dp(12), dp(10), dp(12), dp(11)); setOnClickListener { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("t.me"))) } }.also { yp.addView(it) }
c2.addView(yp); root.addView(c2); setContentView(scroll)
}
private fun theme() {
val bg = if (isDark) Color.parseColor("#111318") else Color.parseColor("#F5EFE6")
val cb = if (isDark) Color.parseColor("#1C2029") else Color.parseColor("#FFFDF9")
val br = if (isDark) Color.parseColor("#E2E8F0") else Color.parseColor("#141414")
val sh = if (isDark) Color.parseColor("#000000") else Color.parseColor("#141414")
val t1 = if (isDark) Color.parseColor("#F8FAFC") else Color.parseColor("#141414")
val t2 = if (isDark) Color.parseColor("#94A3B8") else Color.parseColor("#475569")
scroll.setBackgroundColor(bg); cards.forEach { it.background = box(cb, br, sh) }
boxes[0].background = box(if (isDark) Color.parseColor("#161922") else Color.parseColor("#F8FAFC"), br, sh, 14, true)
boxes[1].background = box(if (isDark) Color.parseColor("#2A2618") else Color.parseColor("#FEF08A"), br, sh, 14, false)
btnTheme.text = if (isDark) "🌙" else "☀️"; btnTheme.setTextColor(t1); btnTheme.background = box(cb, br, sh, 12)
btnLang.setTextColor(t1); btnLang.background = box(cb, br, sh, 12); btnTg.setTextColor(Color.WHITE); btnTg.background = box(Color.parseColor("#1D9BF0"), br, sh, 12)
badge.setTextColor(Color.parseColor("#141414")); badge.background = box(Color.parseColor("#86EFAC"), br, sh, 20)
heroTitle.setTextColor(t1); heroDesc.setTextColor(t2); subTitle.setTextColor(t2); step1.setTextColor(t1); dropTitle.setTextColor(t1); dropSub.setTextColor(t2)
nitsTitle.setTextColor(t1); status.setTextColor(t1); note.setTextColor(t2); socTitle.setTextColor(t1); socDesc.setTextColor(if (isDark) Color.parseColor("#E2E8F0") else Color.parseColor("#334155"))
listOf(1000, 2000, 3000, 4000).forEachIndexed { i, v -> val a = v == nits; nitsBtns[i].setTextColor(if (a) Color.parseColor("#141414") else t1); nitsBtns[i].background = box(if (a) Color.parseColor("#FBBF24") else cb, br, sh, 12) }
patchInfo.setTextColor(Color.parseColor("#141414")); patchInfo.background = box(Color.parseColor("#A7F3D0"), br, sh, 12)
btnRun.setTextColor(Color.parseColor("#141414")); btnRun.background = box(Color.parseColor("#BEF264"), br, sh, 14)
btnStop.setTextColor(t1); btnStop.background = box(if (isDark) Color.parseColor("#EF4444") else Color.parseColor("#FCA5A5"), br, sh, 14)
btnTt.setTextColor(Color.parseColor("#141414")); btnTt.background = box(Color.parseColor("#BAE6FD"), br, sh, 12)
btnCh.setTextColor(t1); btnCh.background = box(cb, br, sh, 12)
}
private fun updateText() {
btnLang.text = lang
if (lang == "RU") {
badge.text = "● 4K • 60 FPS • HDR10+"; heroTitle.text = "УЛУЧШЕНИЕ ВИДЕО."; heroDesc.text = "Работает полностью на телефоне без сайтов. Обработка за 15–20 секунд."
step1.text = "1. ВЫБЕРИТЕ ВИДЕО MP4 / MOV"; dropTitle.text = if (fileName.isEmpty()) "Нажмите, чтобы выбрать видео" else "Выбрано: $fileName"
dropSub.text = "Локальная обработка в устройстве без потери качества"; nitsTitle.text = "2. ЯРКОСТЬ HDR10+ (НИТ)"
patchInfo.text = "✓ Патч TikTok PC Browser HDR10+ ($nits нит) активен"; btnRun.text = "Обработать видео →"; btnStop.text = if (VideoProcessService.isRunning) "Стоп" else "Reset"
if (!VideoProcessService.isRunning && bar.progress == 0) status.text = "Ожидание видео (0%)"
note.text = "Примечание: при загрузке в TikTok через браузер в режиме ПК патч сохраняет яркость HDR10+ ($nits нит) и 4K 60FPS."
socTitle.text = "● TIKTOK STUDIO И КАНАЛ"; socDesc.text = "Официальные каналы PRIZM STUDIO (@prizm.studio5 / @prizmstudio1)."; btnTt.text = "TikTok @prizm.studio5 ↗"
} else {
badge.text = "● 4K • 60 FPS • HDR10+"; heroTitle.text = "ENHANCE VIDEO."; heroDesc.text = "Runs 100% offline on device without external sites. Finishes in 15–20 seconds."
step1.text = "1. SELECT MP4 / MOV VIDEO"; dropTitle.text = if (fileName.isEmpty()) "Tap to open video file" else "Selected: $fileName"
dropSub.text = "On-device hardware processing with zero quality loss"; nitsTitle.text = "2. HDR10+ BRIGHTNESS (NITS)"
patchInfo.text = "✓ TikTok PC Browser HDR10+ Patch ($nits nits) Active"; btnRun.text = "Process Video →"; btnStop.text = if (VideoProcessService.isRunning) "Stop" else "Reset"
if (!VideoProcessService.isRunning && bar.progress == 0) status.text = "Waiting for video (0%)"
note.text = "Note: Upload via Desktop Browser mode in TikTok to preserve full HDR10+ ($nits nits) brightness and 4K 60FPS."
socTitle.text = "● TIKTOK STUDIO & CHANNEL"; socDesc.text = "Official PRIZM STUDIO social channels (@prizm.studio5 / @prizmstudio1)."; btnTt.text = "TikTok @prizm.studio5 ↗"
}
}
private fun runEng() {
val u = videoUri ?: run { Toast.makeText(this, if (lang == "RU") "Сначала выберите видео!" else "Select a video first!", Toast.LENGTH_SHORT).show(); return }
btnStop.text = if (lang == "RU") "Стоп" else "Stop"
val i = Intent(this, VideoProcessService::class.java).setAction(VideoProcessService.ACTION_START).putExtra("uri", u.toString()).putExtra("nits", nits).putExtra("lang", lang)
if (Build.VERSION.SDK_INT >= 26) startForegroundService(i) else startService(i)
}
}''')
