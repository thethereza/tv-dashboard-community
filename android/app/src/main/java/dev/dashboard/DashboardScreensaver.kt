package dev.dashboard

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsHoveredAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.ui.compose.PlayerSurface
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Text
import coil.compose.AsyncImage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

internal data class ScreensaverSpec(
    val idleSeconds: Int,
    val document: JSONObject,
    val widthFraction: Float,
    val panelOpacity: Float,
    val playlist: List<String>,
    val fallback: String?,
)

private val screensaverHttp = OkHttpClient.Builder().callTimeout(5, TimeUnit.SECONDS).build()
private val mediaPath = Regex("/media/screensaver/[a-f0-9]{24}")

internal suspend fun loadScreensaver(endpoint: String, token: String): ScreensaverSpec? =
    withContext(Dispatchers.IO) {
        try {
            val request = Request.Builder().url(endpoint.trimEnd('/') + "/screensaver")
                .header("Authorization", "Bearer $token").build()
            screensaverHttp.newCall(request).execute().use { response ->
                if (response.code in listOf(401, 403, 404)) return@use null
                if (!response.isSuccessful) throw IOException("Screensaver request failed (${response.code})")
                val settings = JSONObject(response.body?.string() ?: throw IOException("Empty screensaver response"))
                val playlist = settings.getJSONArray("playlist")
                val media = (0 until playlist.length()).map(playlist::getString)
                if (media.isEmpty() || media.any { !mediaPath.matches(it) }) {
                    throw IOException("Invalid screensaver playlist")
                }
                ScreensaverSpec(
                    idleSeconds = settings.getInt("idle_seconds").coerceAtLeast(5),
                    document = settings.getJSONObject("document"),
                    widthFraction = settings.getDouble("width_fraction").toFloat().coerceIn(0.1f, 0.45f),
                    panelOpacity = settings.getDouble("panel_opacity").toFloat().coerceIn(0f, 1f),
                    playlist = media,
                    fallback = settings.optString("fallback").takeIf(mediaPath::matches),
                )
            }
        } catch (error: JSONException) {
            throw IOException("Invalid screensaver response", error)
        } catch (error: IllegalArgumentException) {
            throw IOException("Invalid screensaver request", error)
        }
    }

@Composable
internal fun DashboardScreensaver(
    spec: ScreensaverSpec,
    endpoint: String,
    token: String,
    onOpenDetail: (String) -> Unit = {},
    detail: (@Composable () -> Unit)? = null,
    detailError: String? = null,
    onRetryDetail: (() -> Unit)? = null,
    email: JSONObject? = null,
    onRemoteKey: (android.view.KeyEvent) -> Unit = {},
) {
    val context = LocalContext.current
    var launchError by remember { mutableStateOf<String?>(null) }
    var music by remember(endpoint, token) { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(endpoint, token) {
        while (true) {
            music = loadSaverMusic(endpoint, token)
            delay(2_000)
        }
    }
    val panels = spec.document.optJSONArray("panels").objects()
    val firstCard = remember { FocusRequester() }
    val firstCardId = panels.firstOrNull { it.optString("id") in setOf("weather", "agenda", "news") }?.optString("id")

    Box(Modifier.fillMaxSize().background(Color.Black).onPreviewKeyEvent {
        onRemoteKey(it.nativeKeyEvent)
        false
    }) {
        ScreensaverVideo(spec, endpoint, token)
        if (detail != null) detail() else Column(
            Modifier.fillMaxHeight(if (music == null) 1f else .8f).fillMaxWidth(spec.widthFraction).padding(8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            panels.forEach { panel ->
                val data = panel.optJSONObject("data") ?: JSONObject()
                val id = panel.optString("id")
                val title = when (id) {
                    "weather" -> "Weather"
                    "agenda" -> "Calendar"
                    "apps" -> "Apps"
                    else -> "News"
                }
                val shape = RoundedCornerShape(10.dp)
                val interaction = remember(id) { MutableInteractionSource() }
                val focused by interaction.collectIsFocusedAsState()
                val hovered by interaction.collectIsHoveredAsState()
                val showsEmail = id == "news" && email != null
                val action = if (!showsEmail && id in setOf("weather", "agenda", "news")) {
                    (if (id == firstCardId) Modifier.focusRequester(firstCard) else Modifier)
                        .clickable(interaction, indication = null, role = Role.Button) { onOpenDetail(id) }
                } else Modifier
                Column(
                    Modifier.fillMaxWidth().then(if (id == "news") Modifier.weight(1f) else Modifier)
                        .clip(shape)
                        .background(Color(0xFF081323).copy(alpha = spec.panelOpacity))
                        .then(if (focused || hovered) Modifier.border(1.dp, Color(0xFFBFE6FF), shape) else Modifier)
                        .then(action)
                        .padding(8.dp),
                    verticalArrangement = Arrangement.spacedBy(3.dp),
                ) {
                    if (title != "Apps" && !showsEmail) Text(title, color = Color(0xFFBFE6FF), fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
                    when (id) {
                        "weather" -> SaverWeather(panel, data)
                        "agenda" -> SaverCalendar(data)
                        "apps" -> {
                            SaverApps(panel, if (spec.widthFraction >= 0.18f) 6 else 3) { action ->
                                launchError = context.launchDashboardApp(spec.document, action)
                            }
                            launchError?.let { SaverText(it, 2, 9) }
                        }
                        "news" -> if (email != null) SaverEmail(email)
                            else SaverNews(data, panel.optString("body"))
                    }
                }
            }
        }
        if (detail == null) music?.let {
            SaverMusicBadge(it, Modifier.align(Alignment.BottomStart).fillMaxWidth(.2f).fillMaxHeight(.2f).padding(8.dp))
        }
        LaunchedEffect(detail == null, firstCardId) {
            if (detail == null && firstCardId != null && (firstCardId != "news" || email == null)) {
                firstCard.requestFocus()
            }
        }
        if (detailError != null) {
            Row(
                Modifier.align(Alignment.TopEnd).padding(12.dp)
                    .background(Color(0xE6081323), RoundedCornerShape(10.dp)).padding(8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                SaverText(detailError, 2)
                if (onRetryDetail != null) {
                    Button(onClick = onRetryDetail, modifier = Modifier.saverPointerClick(onRetryDetail)) {
                        Text("Retry")
                    }
                }
            }
        }
    }
}

private suspend fun loadSaverMusic(endpoint: String, token: String): JSONObject? = withContext(Dispatchers.IO) {
    runCatching {
        val request = Request.Builder().url(endpoint.trimEnd('/') + "/widgets?screen_id=home&groups=music")
            .header("Authorization", "Bearer $token").build()
        screensaverHttp.newCall(request).execute().use { response ->
            if (!response.isSuccessful) return@use null
            JSONObject(response.body?.string().orEmpty()).optJSONArray("panels").objects().firstOrNull {
                val data = it.optJSONObject("data")
                it.optString("id") == "music" && data?.optBoolean("playing") == true && data.optString("status") == "ready"
            }
        }
    }.getOrNull()
}

@Composable
private fun SaverMusicBadge(panel: JSONObject, modifier: Modifier) {
    val data = panel.getJSONObject("data")
    val timing = playback(data)
    val art = panel.optString("image_url")
    Column(modifier.background(Color(0xD9081323), RoundedCornerShape(10.dp)).padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(50.dp).clip(RoundedCornerShape(6.dp)).background(Color(0xFF23354A)),
                contentAlignment = Alignment.Center) {
                if (art.isBlank()) SaverText("♪", 1, 22)
                else AsyncImage(model = dashboardImage(art), contentDescription = "Cover art",
                    modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            }
            Column(Modifier.weight(1f)) {
                SaverText(data.optString("title"), 2, 10, fontWeight = FontWeight.Bold)
                SaverText(data.optString("artist"), 1, 8)
                SaverText(timing.position, 1, 8)
            }
        }
        Canvas(Modifier.fillMaxWidth().height(3.dp)) {
            val radius = CornerRadius(size.height / 2f)
            drawRoundRect(Color(0xFF374D65), cornerRadius = radius)
            if (timing.progress > 0f) {
                drawRoundRect(saverWeatherPalette.accent, size = Size(size.width * timing.progress, size.height),
                    cornerRadius = radius)
            }
        }
    }
}

internal fun Modifier.saverPointerClick(onClick: () -> Unit): Modifier =
    pointerInput(onClick) { detectTapGestures(onTap = { onClick() }) }

@androidx.annotation.OptIn(UnstableApi::class)
@Composable
private fun ScreensaverVideo(spec: ScreensaverSpec, endpoint: String, token: String) {
    val context = LocalContext.current
    val player = remember(context, endpoint, token) {
        val http = DefaultHttpDataSource.Factory()
            .setDefaultRequestProperties(mapOf("Authorization" to "Bearer $token"))
        ExoPlayer.Builder(context).setMediaSourceFactory(DefaultMediaSourceFactory(http)).build().apply {
            volume = 0f
            repeatMode = Player.REPEAT_MODE_ALL
            playWhenReady = true
        }
    }
    var failures by remember(player, spec.playlist, spec.fallback) { mutableIntStateOf(0) }
    DisposableEffect(player, spec.playlist, spec.fallback) {
        val listener = object : Player.Listener {
            override fun onPlayerError(error: PlaybackException) {
                failures++
            }
        }
        player.addListener(listener)
        onDispose { player.removeListener(listener) }
    }
    DisposableEffect(player) { onDispose { player.release() } }
    LaunchedEffect(player, spec.playlist, spec.fallback, failures) {
        if (failures > 0) {
            val retrySeconds = listOf(2L, 5L, 15L, 30L)
            delay(retrySeconds[(failures - 1).coerceAtMost(retrySeconds.lastIndex)] * 1000)
        }
        val paths = if (failures % 2 == 1 && spec.fallback != null) listOf(spec.fallback) else spec.playlist
        player.setMediaItems(paths.map { MediaItem.fromUri(endpoint.trimEnd('/') + it) })
        player.prepare()
    }
    // The fullscreen surface sits outside clipped cards and can render at the TV's native resolution.
    PlayerSurface(player = player, modifier = Modifier.fillMaxSize())
}

@Composable
private fun SaverText(value: String, lines: Int, size: Int = 12, modifier: Modifier = Modifier,
                      color: Color = Color(0xFFEDF7FF), fontWeight: FontWeight = FontWeight.Normal) {
    Text(value, modifier = modifier, color = color, fontSize = size.sp, lineHeight = (size + 2).sp,
        fontWeight = fontWeight, maxLines = lines, overflow = TextOverflow.Ellipsis)
}

private val saverWeatherPalette = Palette(
    Color.Black, Color(0xFF081323), Color(0xFFBFE6FF), Color(0xFFEDF7FF),
    Color(0xFFB4BAC6), Color(0xFFFFCD6F),
)

@Composable
private fun SaverWeather(panel: JSONObject, data: JSONObject) {
    val today = if (data.has("today")) data.optJSONObject("today") else data.optJSONArray("weekly")?.optJSONObject(0)
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        WeatherSymbol(data.optString("icon", "cloud"), saverWeatherPalette, Modifier.size(31.dp))
        Column(Modifier.weight(1f)) {
            SaverText(panel.optString("temperature") + data.optString("unit"), 1, 18)
            SaverText(data.optString("condition"), 1, 10)
        }
        today?.let { SaverText("H " + it.optString("high") + "   L " + it.optString("low"), 1, 10) }
    }
    val hours = data.optJSONArray("forecast_6h").objects()
    if (hours.isNotEmpty()) SaverForecastChart(hours)
    val nextRain = data.optString("next_rain")
    if (nextRain.isNotBlank()) SaverText(nextRain, 1, 9)
}

@Composable
private fun SaverForecastChart(hours: List<JSONObject>) {
    val temperature = hours.map { it.optDouble("temperature").takeIf(Double::isFinite) }
    val rain = hours.map { it.optDouble("precipitation").takeIf(Double::isFinite) }
    val validTemperatures = temperature.filterNotNull()
    val minTemp = validTemperatures.minOrNull() ?: 0.0
    val maxTemp = validTemperatures.maxOrNull() ?: minTemp
    val span = (maxTemp - minTemp).coerceAtLeast(4.0)
    val floor = (minTemp + maxTemp - span) / 2
    val warmth = saverWeatherPalette.warm
    val precipitationColor = saverWeatherPalette.accent

    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        SaverText("6-HOUR TEMP", 1, 7, color = warmth)
        SaverText("RAIN CHANCE", 1, 7, color = precipitationColor)
    }
    Canvas(Modifier.fillMaxWidth().height(29.dp)) {
        val step = size.width / hours.size
        val base = size.height - 1.dp.toPx()
        drawLine(precipitationColor.copy(alpha = .24f), Offset(0f, base), Offset(size.width, base))
        var previous: Offset? = null
        hours.indices.forEach { index ->
            val x = (index + .5f) * step
            rain[index]?.let {
                val barHeight = (it.coerceIn(0.0, 100.0) / 100 * size.height * .8).toFloat()
                if (barHeight > 0) drawRect(precipitationColor.copy(alpha = .6f),
                    Offset(x - step * .23f, base - barHeight), Size(step * .46f, barHeight))
            }
            val point = temperature[index]?.let {
                Offset(x, size.height * (.14f + .6f * (1 - (it - floor) / span).toFloat()))
            }
            if (point != null) {
                previous?.let { drawLine(warmth, it, point, 1.5.dp.toPx()) }
                drawCircle(warmth, 1.7.dp.toPx(), point)
            }
            previous = point
        }
    }
    Row(Modifier.fillMaxWidth()) {
        hours.forEachIndexed { index, hour ->
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                SaverText(hour.optString("label"), 1, 7)
                SaverText(temperature[index]?.let { "${kotlin.math.round(it).toInt()}°" } ?: "—", 1, 8, color = warmth)
                SaverText(rain[index]?.let { "${kotlin.math.round(it).toInt()}%" } ?: "—", 1, 7, color = precipitationColor)
            }
        }
    }
}

@Composable
private fun SaverCalendar(data: JSONObject) {
    val items = data.optJSONArray("items").objects().take(4)
    if (items.isEmpty()) SaverText(data.optString("empty", "No upcoming events"), 1, 9)
    items.forEach { item ->
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp),
            verticalAlignment = Alignment.CenterVertically) {
            SaverText(item.optString("day"), 1, 7, Modifier.weight(.23f), fontWeight = FontWeight.Bold)
            SaverText(item.optString("time"), 1, 7, Modifier.weight(.19f), fontWeight = FontWeight.Bold)
            SaverText(item.optString("title"), 1, 9, Modifier.weight(.58f))
        }
    }
}

@Composable
private fun SaverApps(panel: JSONObject, columns: Int, launch: (String) -> Unit) {
    val packages = panel.optJSONObject("data")?.optJSONArray("icons").objects()
        .associate { it.optString("action_id") to it.optString("package_name") }
    panel.optJSONArray("actions").objects().chunked(columns).forEach { row ->
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
            row.forEach { app ->
                val id = app.getString("id")
                Button(
                    onClick = { launch(id) },
                    modifier = Modifier.weight(1f).height(27.dp).semantics {
                        contentDescription = app.optString("label")
                    },
                    contentPadding = PaddingValues(0.dp),
                    colors = ButtonDefaults.colors(
                        containerColor = Color.White.copy(alpha = 0.12f),
                        focusedContainerColor = Color(0xFF346D91),
                    ),
                ) {
                    AppLogo(packages[id].orEmpty(), app.optString("glyph"), app.optString("tint"), Modifier.size(20.dp))
                }
            }
            repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
        }
    }
}

@Composable
private fun SaverNews(data: JSONObject, defaultText: String) {
    val rows = data.optJSONArray("briefings").objects()
    if (rows.isEmpty()) {
        SaverText(data.optString("headline", defaultText), 3, 9)
        return
    }
    val scroll = rows.size > 1 && data.optBoolean("auto_scroll", true)
    val seconds = data.optInt("scroll_seconds", 8).coerceAtLeast(4)
    SaverScrollingList(rows, scroll, seconds) { item ->
        SaverText(item.optString("title"), 2, 8, Modifier.fillMaxWidth())
    }
}

@Composable
private fun SaverEmail(panel: JSONObject) {
    val data = panel.optJSONObject("data")
    val rows = data?.optJSONArray("items").objects()
    SaverText(panel.optString("title"), 1, 9, fontWeight = FontWeight.Bold)
    if (rows.isEmpty()) {
        SaverText(data?.optString("empty", "No actionable email").orEmpty(), 2, 7)
        return
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val move = rows.size > 1 && (rows.size * 24 + (rows.size - 1) * 5).dp > maxHeight
        SaverScrollingList(rows, move, 8) { item ->
            Column(Modifier.fillMaxWidth().height(24.dp)) {
                SaverText(item.optString("title"), 1, 7, fontWeight = FontWeight.Medium)
                SaverText(item.optString("subtitle"), 2, 6)
            }
        }
    }
}

@Composable
private fun SaverScrollingList(rows: List<JSONObject>, scroll: Boolean, seconds: Int, row: @Composable (JSONObject) -> Unit) {
    val keys = rows.map { it.optString("key", it.optString("title")) }
    val state = rememberLazyListState()
    LaunchedEffect(keys, scroll, seconds) {
        state.scrollToItem(0)
        if (scroll) {
            val interval = seconds * 1000L
            while (true) {
                delay(interval)
                state.animateScrollToItem(state.firstVisibleItemIndex + 1)
            }
        }
    }
    LazyColumn(state = state, modifier = Modifier.fillMaxSize(), userScrollEnabled = false,
        verticalArrangement = Arrangement.spacedBy(5.dp)) {
        items(if (scroll) Int.MAX_VALUE else rows.size) { index ->
            row(rows[index % rows.size])
        }
    }
}

private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull(::optJSONObject)
