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

    @Test
    fun silence() {
        assertTrue(isSilent(FloatArray(SAMPLE_RATE)))
        assertTrue(isSilent(FloatArray(0)))
        assertFalse(isSilent(FloatArray(SAMPLE_RATE) + speech(1)))
    }
}
