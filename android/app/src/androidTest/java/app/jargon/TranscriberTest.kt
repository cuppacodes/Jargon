package app.jargon

import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Runs the real model on the device; see `adb logcat -s Jargon` for speed and memory. */
@RunWith(AndroidJUnit4::class)
class TranscriberTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val transcriber = Transcriber(instrumentation.targetContext.assets)

    private fun speech(): FloatArray {
        val bytes = instrumentation.context.assets.open("speech.wav").use { it.readBytes() }
        val pcm = ByteBuffer.wrap(bytes, 44, bytes.size - 44).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        return FloatArray(pcm.remaining()) { pcm.get(it) / 32768f }
    }

    private fun measure(name: String, samples: FloatArray): String {
        val began = SystemClock.elapsedRealtime()
        val text = transcriber.transcribe(samples)
        val took = SystemClock.elapsedRealtime() - began
        val (now, peak) = memory()
        Log.i("Jargon", "$name: ${samples.size / SAMPLE_RATE} s in $took ms, $now MB, peak $peak MB: $text")
        return text
    }

    @Test
    fun transcribes() {
        val (before, _) = memory()
        val began = SystemClock.elapsedRealtime()
        transcriber.load()
        val (loaded, peak) = memory()
        Log.i("Jargon", "load: ${SystemClock.elapsedRealtime() - began} ms, $before -> $loaded MB, peak $peak MB")

        val text = measure("short", speech())
        assertTrue(text, text.contains("old portrait", ignoreCase = true))

        val twoMinutes = (1..MAX_SECONDS * SAMPLE_RATE / speech().size).map { speech() }.reduce { a, b -> a + b }
        measure("long", twoMinutes)
        assertEquals("", measure("silence", FloatArray(SAMPLE_RATE * 2)))

        transcriber.unload()
        Log.i("Jargon", "unloaded: ${memory().first} MB")
        assertTrue(measure("reloaded", speech()).isNotEmpty())
        transcriber.unload()
    }
}
