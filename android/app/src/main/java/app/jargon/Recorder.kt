package app.jargon

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlin.concurrent.thread

const val MAX_SECONDS = 120

/** Records the microphone into memory. [onFull] runs on another thread at [MAX_SECONDS]. */
class Recorder(private val onFull: () -> Unit) {
    private val samples = ShortArray(MAX_SECONDS * SAMPLE_RATE)
    private var size = 0
    private var worker: Thread? = null
    @Volatile private var recording = false

    @SuppressLint("MissingPermission") // MainActivity asks first
    fun start() {
        val format = AudioFormat.ENCODING_PCM_16BIT
        val channel = AudioFormat.CHANNEL_IN_MONO
        val buffer = maxOf(AudioRecord.getMinBufferSize(SAMPLE_RATE, channel, format), SAMPLE_RATE)
        val source = MediaRecorder.AudioSource.VOICE_RECOGNITION
        val mic = AudioRecord(source, SAMPLE_RATE, channel, format, buffer)
        try {
            mic.startRecording()
            check(mic.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "the microphone is busy" }
        } catch (e: IllegalStateException) {
            mic.release()
            throw e
        }
        size = 0
        recording = true
        worker = thread(name = "recorder") {
            while (recording && size < samples.size) {
                val read = mic.read(samples, size, minOf(SAMPLE_RATE / 10, samples.size - size))
                if (read < 0) break
                size += read
            }
            mic.stop()
            mic.release()
            if (recording) onFull()
        }
    }

    fun stop(): FloatArray {
        recording = false
        worker?.join()
        worker = null
        return FloatArray(size) { samples[it] / 32768f }
    }
}
