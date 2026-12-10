package app.jargon

import android.content.res.AssetManager
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineTransducerModelConfig

/** NVIDIA Parakeet TDT 110M, bundled with the app. Safe to call from any thread. */
class Transcriber(private val assets: AssetManager) {
    private var recognizer: OfflineRecognizer? = null

    @Synchronized
    fun load(): OfflineRecognizer = recognizer ?: OfflineRecognizer(
        assets,
        OfflineRecognizerConfig(
            modelConfig = OfflineModelConfig(
                transducer = OfflineTransducerModelConfig(
                    encoder = "model/encoder.int8.onnx",
                    decoder = "model/decoder.int8.onnx",
                    joiner = "model/joiner.int8.onnx",
                ),
                tokens = "model/tokens.txt",
                modelType = "nemo_transducer",
                numThreads = Runtime.getRuntime().availableProcessors().coerceAtMost(4),
            ),
        ),
    ).also { recognizer = it }

    @Synchronized
    fun transcribe(samples: FloatArray): String {
        val model = load()
        return split(samples).filterNot(::isSilent).map { piece ->
            val stream = model.createStream()
            try {
                stream.acceptWaveform(piece, SAMPLE_RATE)
                model.decode(stream)
                model.getResult(stream).text.trim()
            } finally {
                stream.release()
            }
        }.filter(String::isNotEmpty).joinToString(" ")
    }

    /** Frees the model's memory; the next use loads it again. */
    @Synchronized
    fun unload() {
        recognizer?.release()
        recognizer = null
    }
}
