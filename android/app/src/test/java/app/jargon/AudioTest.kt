package app.jargon

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AudioTest {
    private fun speech(seconds: Int) = FloatArray(seconds * SAMPLE_RATE) { if (it % 2 == 0) 0.2f else -0.2f }

    @Test
    fun shortRecordingsStayWhole() {
        assertEquals(1, split(speech(20)).size)
        assertEquals(1, split(FloatArray(0)).size)
    }

    @Test
    fun longRecordingsAreCutInThePause() {
        val samples = speech(30)
        samples.fill(0f, 14 * SAMPLE_RATE, 15 * SAMPLE_RATE)
        val pieces = split(samples)
        assertEquals(2, pieces.size)
        assertTrue(pieces[0].size in 14 * SAMPLE_RATE..15 * SAMPLE_RATE)
    }

    @Test
    fun nothingIsLostOrTooLong() {
        val samples = FloatArray(MAX_SECONDS * SAMPLE_RATE) { (it % 1000) / 1000f }
        val pieces = split(samples)
        assertTrue(pieces.all { it.size <= 20 * SAMPLE_RATE })
        assertArrayEquals(samples, pieces.reduce { a, b -> a + b }, 0f)
    }

    private fun tone(seconds: Double, level: Float) =
        FloatArray((seconds * SAMPLE_RATE).toInt()) { level * kotlin.math.sin(it / 5f) }

    private fun hiss(seconds: Double, level: Float): FloatArray {
        val random = java.util.Random(0)
        return FloatArray((seconds * SAMPLE_RATE).toInt()) { level * random.nextGaussian().toFloat() }
    }

    private fun FloatArray.plus(other: FloatArray) = FloatArray(size) { this[it] + other[it] }

    private fun rms(samples: FloatArray, from: Int, to: Int) =
        kotlin.math.sqrt((from until to).sumOf { samples[it].toDouble() * samples[it] } / (to - from))

    @Test
    fun hearsSpeechButNotSilenceOrHiss() {
        assertFalse(isHeard(FloatArray(SAMPLE_RATE)))
        assertFalse(isHeard(FloatArray(0)))
        assertFalse(isHeard(hiss(3.0, 0.003f)))
        assertTrue(isHeard(FloatArray(SAMPLE_RATE) + speech(1)))
        // A quiet microphone: speech around 0.005 over faint hiss.
        val quiet = FloatArray(SAMPLE_RATE) + tone(1.5, 0.007f) + FloatArray(SAMPLE_RATE * 3 / 2)
        assertTrue(isHeard(quiet.plus(hiss(4.0, 0.0003f))))
    }

    @Test
    fun liftsAVoiceThatMovesAway() {
        val audio = (FloatArray(SAMPLE_RATE) + tone(2.0, 0.1f) + tone(2.0, 0.005f) + FloatArray(SAMPLE_RATE))
            .plus(hiss(6.0, 0.0003f))
        val even = evenOut(audio)
        val near = rms(audio, SAMPLE_RATE, 3 * SAMPLE_RATE)
        assertEquals(near, rms(even, SAMPLE_RATE, 3 * SAMPLE_RATE), near * 0.05)
        assertTrue(rms(even, 4 * SAMPLE_RATE, 5 * SAMPLE_RATE) > 5 * rms(audio, 4 * SAMPLE_RATE, 5 * SAMPLE_RATE))
    }

    @Test
    fun steadySpeechIsLeftAlone() {
        val audio = tone(3.0, 0.1f)
        assertArrayEquals(audio, evenOut(audio), 1e-6f)
    }

    @Test
    fun nothingIsCutOffAndFaintAudioGetsAChanceAtTheEnd() {
        val speechThenFaint = FloatArray(SAMPLE_RATE / 2) + speech(1) + FloatArray(SAMPLE_RATE)
        assertEquals(listOf(speechThenFaint.size), speechPieces(speechThenFaint).map { it.size })
        val faint = (FloatArray(SAMPLE_RATE / 2) + tone(1.0, 0.0004f) + FloatArray(SAMPLE_RATE / 2))
            .plus(hiss(2.0, 0.0002f))
        assertEquals(1, speechPieces(faint).size)
        assertEquals(0, speechPieces(faint.copyOf(SAMPLE_RATE / 2)).size) // too short to trust
        assertEquals(0, speechPieces(FloatArray(2 * SAMPLE_RATE)).size) // a muted mic
    }
}
