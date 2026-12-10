package app.jargon

const val SAMPLE_RATE = 16_000

private const val LONGEST_PIECE = 20 * SAMPLE_RATE
private const val SHORTEST_PIECE = 10 * SAMPLE_RATE
private const val WINDOW = SAMPLE_RATE / 5
private const val SILENCE = 0.003f // root mean square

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

fun isSilent(samples: FloatArray): Boolean =
    (0..samples.size - WINDOW step WINDOW).all { loudness(samples, it) < SILENCE }

/** The middle of the quietest window between two positions. */
private fun quietest(samples: FloatArray, from: Int, to: Int): Int =
    (from..to - WINDOW step WINDOW / 4).minBy { loudness(samples, it) } + WINDOW / 2

private fun loudness(samples: FloatArray, at: Int): Float {
    var sum = 0f
    for (i in at until at + WINDOW) sum += samples[i] * samples[i]
    return kotlin.math.sqrt(sum / WINDOW)
}
