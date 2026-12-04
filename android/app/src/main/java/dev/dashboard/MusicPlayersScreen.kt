@file:OptIn(androidx.compose.ui.ExperimentalComposeUiApi::class)
package dev.dashboard

import android.view.MotionEvent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInteropFilter
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Text
import coil.compose.AsyncImage
import org.json.JSONObject

/** Independent Spotify/MPD cards share presentation, never a selected-source switch. */
@Composable internal fun MusicPlayerPanel(item: JSONObject, p: Palette, focus: Modifier, onAction: (String) -> Unit) {
    val data = item.optJSONObject("data") ?: JSONObject()
    val timing = playback(data)
    val spotify = data.optString("source") == "spotify"
    val accent = if (spotify) Color(0xFF70DCA1) else p.accent
    val raw = data.optJSONArray("controls")
    val controls = (0 until (raw?.length() ?: 0)).map { raw!!.getJSONObject(it) }
    val firstEnabled = controls.indexOfFirst { it.optBoolean("enabled", true) }
    ControlBox(item, p, focus.fillMaxSize()) { entered, first ->
        Row(Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
            PlayerArtwork(item.optString("image_url"), data.optString("source_label"), accent, p, Modifier.fillMaxHeight().aspectRatio(1f))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    Box(Modifier.size(5.dp).clip(RoundedCornerShape(3.dp)).background(if(data.optBoolean("playing")) accent else p.muted))
                    Text(data.optString("state_label"), fontSize = 8.sp, letterSpacing = 1.sp, color = accent)
                    if (data.optString("status") in listOf("stale", "unavailable")) Text("· ${data.optString("status").uppercase()}", color = p.warm, fontSize = 8.sp)
                }
                Text(data.optString("title"), color = p.text, fontSize = 18.sp, lineHeight = 21.sp, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(data.optString("artist"), color = p.muted, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (data.optString("album").isNotBlank()) Text(data.getString("album"), color = p.muted.copy(alpha = .8f), fontSize = 9.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        Spacer(Modifier.height(5.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.weight(1f).height(2.dp).background(p.muted.copy(alpha = .15f))) {
                Box(Modifier.fillMaxWidth(timing.progress.coerceIn(0f, 1f)).fillMaxHeight().background(accent))
            }
            Text(timing.position, color = p.muted, fontSize = 8.sp, style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"))
        }
        Spacer(Modifier.height(6.dp))
        Row(Modifier.fillMaxWidth().height(29.dp), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            controls.forEachIndexed { i, control ->
                val enabled = control.optBoolean("enabled", true)
                val click = { if (enabled) onAction(control.getString("id")) }
                Button(onClick = click, enabled = enabled,
                    modifier = (if (i == firstEnabled) Modifier.focusRequester(first) else Modifier)
                        .focusProperties { canFocus = entered && enabled }
                        .pointerInteropFilter { event -> when (event.actionMasked) {
                            MotionEvent.ACTION_DOWN -> true
                            MotionEvent.ACTION_UP -> { click(); true }
                            else -> false
                        }}.weight(if(i == 3) 1.35f else 1f).fillMaxHeight(),
                    contentPadding = PaddingValues(horizontal = 3.dp, vertical = 0.dp),
                    shape = ButtonDefaults.shape(RoundedCornerShape(7.dp)),
                    scale = ButtonDefaults.scale(focusedScale = 1.025f),
                    colors = ButtonDefaults.colors(containerColor = accent.copy(alpha = if(i == 3) .15f else .07f), contentColor = p.text, focusedContainerColor = accent, focusedContentColor = p.background, disabledContainerColor = p.panel.copy(alpha = .45f), disabledContentColor = p.muted.copy(alpha = .35f))) {
                    Text(if(i == 3) "Browse ${data.optString("source_label")}" else control.optString("glyph", control.optString("label")),
                        modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Center, fontSize = if(i == 3) 10.sp else 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

@Composable private fun PlayerArtwork(url: String, label: String, accent: Color, p: Palette, modifier: Modifier) {
    val context = LocalContext.current
    val request = remember(url) {
        val prefs = context.getSharedPreferences("connection", 0)
        coil.request.ImageRequest.Builder(context).data(if(url.startsWith("/artwork/")) prefs.getString("backend", "") + url else url).apply {
            if (url.startsWith("/artwork/")) addHeader("Authorization", "Bearer " + prefs.getString("token", ""))
        }.size(320).crossfade(false).build()
    }
    Box(modifier.clip(RoundedCornerShape(9.dp)).background(Brush.linearGradient(listOf(accent.copy(alpha = .18f), p.panel))), contentAlignment = Alignment.Center) {
        Text(label.take(1), fontSize = 36.sp, fontWeight = FontWeight.Light, color = accent.copy(alpha = .5f))
        if(url.isNotBlank()) AsyncImage(model = request, contentDescription = null, modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
    }
}
