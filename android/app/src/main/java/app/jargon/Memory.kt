package app.jargon

import java.io.File

/** This app's resident memory in MB: now, and the most so far. */
fun memory(): Pair<Int, Int> {
    val status = File("/proc/self/status").readLines()
    fun megabytes(key: String) =
        status.first { it.startsWith(key) }.filter(Char::isDigit).toInt() / 1024
    return megabytes("VmRSS:") to megabytes("VmHWM:")
}
