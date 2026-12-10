package app.jargon

import android.Manifest.permission.RECORD_AUDIO
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
import android.widget.Button
import android.widget.TextView
import java.util.concurrent.Executors

private const val UNLOAD_AFTER_MS = 60_000L

class MainActivity : Activity() {
    private enum class State { IDLE, RECORDING, TRANSCRIBING }

    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private val transcriber by lazy { Transcriber(applicationContext.assets) }
    private val recorder = Recorder(onFull = { main.post(::stop) })
    private val unload = Runnable { worker.execute { transcriber.unload() } }
    private var state = State.IDLE

    private val status by lazy { findViewById<TextView>(R.id.status) }
    private val text by lazy { findViewById<TextView>(R.id.text) }
    private val stats by lazy { findViewById<TextView>(R.id.stats) }
    private val copy by lazy { findViewById<Button>(R.id.copy) }
    private val toggle by lazy { findViewById<Button>(R.id.toggle) }

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        setContentView(R.layout.main)
        toggle.setOnClickListener { if (state == State.IDLE) start() else stop() }
        copy.setOnClickListener {
            getSystemService(ClipboardManager::class.java)
                .setPrimaryClip(ClipData.newPlainText("Jargon", text.text))
        }
    }

    override fun onStop() {
        super.onStop()
        stop() // Android silences the microphone of apps you leave
    }

    override fun onDestroy() {
        super.onDestroy()
        main.removeCallbacks(unload)
        worker.execute { transcriber.unload() }
        worker.shutdown()
    }

    override fun onRequestPermissionsResult(code: Int, names: Array<String>, results: IntArray) {
        if (results.firstOrNull() == PERMISSION_GRANTED) start()
        else status.setText(R.string.needs_microphone)
    }

    private fun start() {
        if (checkSelfPermission(RECORD_AUDIO) != PERMISSION_GRANTED) {
            requestPermissions(arrayOf(RECORD_AUDIO), 0)
            return
        }
        try {
            recorder.start()
        } catch (e: IllegalStateException) {
            fail(e)
            return
        }
        main.removeCallbacks(unload)
        show(State.RECORDING, getString(R.string.recording))
        worker.execute { runCatching { transcriber.load() } } // ready by the time you stop
    }

    private fun stop() {
        if (state != State.RECORDING) return
        val samples = recorder.stop()
        show(State.TRANSCRIBING, getString(R.string.transcribing))
        worker.execute {
            val began = SystemClock.elapsedRealtime()
            val result = runCatching { transcriber.transcribe(samples) }
            val took = (SystemClock.elapsedRealtime() - began) / 1000f
            main.post { result.fold({ finish(it, samples.size, took) }, ::fail) }
        }
    }

    private fun finish(result: String, samples: Int, took: Float) {
        val (now, peak) = memory()
        text.text = result
        stats.text = getString(R.string.stats, samples / SAMPLE_RATE.toFloat(), took, now, peak)
        copy.isEnabled = result.isNotEmpty()
        val message = if (result.isEmpty()) R.string.nothing_heard else R.string.done
        show(State.IDLE, getString(message))
        main.postDelayed(unload, UNLOAD_AFTER_MS)
    }

    private fun fail(error: Throwable) {
        Log.e("Jargon", "Dictation failed", error)
        show(State.IDLE, getString(R.string.failed, error.message))
    }

    private fun show(new: State, message: String) {
        state = new
        status.text = message
        toggle.setText(if (new == State.RECORDING) R.string.stop else R.string.start)
        toggle.isEnabled = new != State.TRANSCRIBING
        if (new == State.RECORDING) window.addFlags(FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(FLAG_KEEP_SCREEN_ON)
    }
}
