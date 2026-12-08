package dev.dashboard

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Text
import org.json.JSONArray
import org.json.JSONObject
import java.text.DecimalFormat
import kotlin.math.abs

private val sensors = listOf(
    "temperature" to "Outdoor Temperature",
    "power" to "Power Usage",
    "aqi" to "AQI",
)

private data class SensorPoint(val position: Float, val value: Double?)

@Composable
internal fun SensorTrends(item: JSONObject, palette: Palette, theme: JSONObject, modifier: Modifier) {
    val data = item.optJSONObject("data")
    val readings = data?.optJSONObject("sensor_readings")
    val history = data?.optJSONObject("sensor_history")
    val format = remember { DecimalFormat("0.#") }
    val shape = RoundedCornerShape(theme.optInt("cornerRadius", 18).dp)
    Column(
        modifier.clip(shape)
            .background(palette.panel.copy(alpha = theme.optDouble("panelOpacity", .94).toFloat()))
            .border(.65.dp, palette.accent.copy(alpha = .13f), shape)
            .padding(horizontal = 10.dp, vertical = 5.dp)
    ) {
        val configured = data?.optJSONArray("sensor_keys")
        val keys = (0 until (configured?.length() ?: 0)).mapNotNull { configured?.optString(it) }.toSet()
        sensors.filter { (key, _) -> key in keys }.forEachIndexed { index, (key, label) ->
            val reading = readings?.optJSONObject(key)
            val value = reading?.optString("value")?.toDoubleOrNull()
            val unit = reading?.optString("unit").orEmpty()
            val caption = if (value == null) "—" else listOf(format.format(value), unit)
                .filter { it.isNotEmpty() }.joinToString(" ")
            val color = when (index) {
                0 -> palette.accent
                1 -> palette.warm
                else -> palette.text
            }
            Row(
                Modifier.fillMaxWidth().weight(1f),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f).fillMaxSize()) {
                    Text(label, color = palette.muted, fontSize = 10.sp, lineHeight = 12.sp)
                    SensorSparkline(history?.optJSONArray(key), color, Modifier.fillMaxWidth().weight(1f))
                }
                Text(
                    caption, Modifier.width(80.dp), color = palette.text, fontSize = 16.sp,
                    textAlign = TextAlign.End, maxLines = 1,
                )
            }
        }
        val endLabel = when (data?.optString("sensor_history_status")) {
            "ready" -> "Now"
            "stale" -> "History delayed"
            "unavailable" -> "History unavailable"
            else -> "Loading history"
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("3h ago", color = palette.muted, fontSize = 8.sp, lineHeight = 10.sp)
            Text(endLabel, color = palette.muted, fontSize = 8.sp, lineHeight = 10.sp)
        }
    }
}

@Composable
private fun SensorSparkline(series: JSONArray?, color: Color, modifier: Modifier) {
    val points = remember(series?.toString()) {
        (0 until (series?.length() ?: 0)).mapNotNull { index ->
            val point = series?.optJSONObject(index) ?: return@mapNotNull null
            val position = point.optDouble("position")
            if (position !in 0.0..1.0) return@mapNotNull null
            SensorPoint(position.toFloat(), point.optDouble("value").takeIf(Double::isFinite))
        }
    }
    val values = remember(points) { points.mapNotNull { it.value } }
    Canvas(modifier) {
        val low = values.minOrNull() ?: return@Canvas
        val high = values.maxOrNull() ?: return@Canvas
        val padding = if (low == high) maxOf(abs(low) * .01, 1.0) else (high - low) * .08
        val bottom = low - padding
        val range = high + padding - bottom
        fun y(value: Double) = size.height * (1 - (value - bottom) / range).toFloat()

        val path = Path()
        var previousY: Float? = null
        for ((position, value) in points) {
            val x = position * size.width
            previousY?.let { path.lineTo(x, it) }
            val currentY = value?.let(::y)
            if (currentY != null) {
                if (previousY == null) path.moveTo(x, currentY) else path.lineTo(x, currentY)
                drawCircle(color, radius = .8.dp.toPx(), center = Offset(x, currentY))
            }
            previousY = currentY
        }
        previousY?.let { path.lineTo(size.width, it) }
        drawPath(path, color, style = Stroke(1.3.dp.toPx()))
    }
}
