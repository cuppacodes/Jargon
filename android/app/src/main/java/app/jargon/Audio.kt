package app.jargon

import kotlin.math.abs
import kotlin.math.sqrt

const val SAMPLE_RATE = 16_000

private const val LONGEST_PIECE = 20 * SAMPLE_RATE
private const val SHORTEST_PIECE = 10 * SAMPLE_RATE
private const val WINDOW = SAMPLE_RATE / 5

// Finding speech and evening out its loudness, as the desktop app does (see trim.py there).
private const val FRAME = SAMPLE_RATE / 50 // 20 ms
private const val QUIETEST_SPEECH = 0.0006f // root mean square, for samples in -1..1
private const val LOUDNESS_THRESHOLD = 0.01f
private const val ABOVE_BACKGROUND = 4f // about 12 dB
private const val MIN_VOICED_FRAMES = 15 // 0.3 s
private const val MIN_UNSURE = SAMPLE_RATE // the model hears "Okay." in shorter noise
private const val LEVEL_WINDOW = 50 // frames: about a second
private const val LEEWAY = 2f // 6 dB
private const val MAX_LIFT = 20f // 26 dB

/**
 * Cuts long recordings at their quietest moments. The model's memory use grows with the length
 * of what it is given, so this keeps it level however long you speak.
 */
fun split(samples: FloatArray): List<FloatArray> {
    val pieces = mutableListOf<FloatArray>()
    var start = 0
    while (samples.size - start > LONGEST_PIECE) {
        val end = quietest(samples, start + SHORTEST_PIECE, start + LONGEST_PIECE)
        pieces += samples.copyOfRange(start, end)
        start = end
    }
    return pieces + samples.copyOfRange(start, samples.size)
}

/**
 * The pieces to give the model, in order. Nothing is cut off: a voice that fades as you move
 * away looks like silence by loudness alone. A piece too faint to be sure of joins the next one;
 * at the end it is used only if it is long enough not to fool the model.
 */
fun speechPieces(samples: FloatArray): List<FloatArray> {
    val pieces = mutableListOf<FloatArray>()
    var held = FloatArray(0)
    val parts = split(evenOut(samples))
    parts.forEachIndexed { i, part ->
        val audio = held + part
        val last = i == parts.lastIndex
        val sure = isHeard(audio)
        if (sure || (last && audio.size >= MIN_UNSURE && audio.any { abs(it) > QUIETEST_SPEECH })) {
            pieces += audio
            held = FloatArray(0)
        } else {
            held = audio
        }
    }
    return pieces
}

/** Whether there is at least 0.3 s that stands out from the recording's own background. */
fun isHeard(samples: FloatArray): Boolean {
    val rms = frameLoudness(samples)
    if (rms.isEmpty()) return false
    val threshold = (percentile(rms, 10f) * ABOVE_BACKGROUND).coerceIn(QUIETEST_SPEECH, LOUDNESS_THRESHOLD)
    return rms.count { it > threshold } >= MIN_VOICED_FRAMES
}

/** Lifts stretches more than 6 dB quieter than the loudest towards it; never turns anything down. */
fun evenOut(samples: FloatArray): FloatArray {
    val rms = frameLoudness(samples)
    if (rms.isEmpty()) return samples
    val peaks = FloatArray(rms.size) { i -> window(rms, i, LEVEL_WINDOW).max() }
    val loudness = FloatArray(rms.size) { i -> window(peaks, i, LEVEL_WINDOW / 2).average().toFloat() }
    val floor = maxOf(percentile(rms, 10f), 1e-5f) * 8 // don't lift pauses into loud hiss
    val target = percentile(loudness, 95f) / LEEWAY
    val gain = FloatArray(rms.size) { i -> (target / maxOf(loudness[i], floor)).coerceIn(1f, MAX_LIFT) }
    return FloatArray(samples.size) { n ->
        // Interpolate between frame centres, as numpy.interp does.
        val position = (n - FRAME / 2f) / FRAME
        val i = position.toInt().coerceIn(0, gain.lastIndex)
        val next = (i + 1).coerceAtMost(gain.lastIndex)
        val t = (position - i).coerceIn(0f, 1f)
        (samples[n] * (gain[i] + (gain[next] - gain[i]) * t)).coerceIn(-1f, 1f)
    }
}

private fun frameLoudness(samples: FloatArray): FloatArray =
    FloatArray(samples.size / FRAME) { loudness(samples, it * FRAME, FRAME) }

/** The values around position i, as many as width (fewer at the ends: the ends are repeated). */
private fun window(values: FloatArray, i: Int, width: Int): List<Float> =
    (i - width / 2 until i - width / 2 + width).map { values[it.coerceIn(0, values.lastIndex)] }

/** As numpy.percentile does it, with linear interpolation. */
private fun percentile(values: FloatArray, p: Float): Float {
    val sorted = values.sorted()
    val position = p / 100 * sorted.lastIndex
    val below = position.toInt()
    val above = (below + 1).coerceAtMost(sorted.lastIndex)
    return sorted[below] + (sorted[above] - sorted[below]) * (position - below)
}

/** The middle of the quietest window between two positions. */
private fun quietest(samples: FloatArray, from: Int, to: Int): Int =
    (from..to - WINDOW step WINDOW / 4).minBy { loudness(samples, it, WINDOW) } + WINDOW / 2

private fun loudness(samples: FloatArray, at: Int, size: Int): Float {
    var sum = 0f
    for (i in at until at + size) sum += samples[i] * samples[i]
    return sqrt(sum / size)
}
