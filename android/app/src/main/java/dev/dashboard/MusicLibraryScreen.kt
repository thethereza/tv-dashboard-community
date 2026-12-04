@file:OptIn(androidx.compose.ui.ExperimentalComposeUiApi::class)

package dev.dashboard

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.input.pointer.pointerInteropFilter
import android.view.MotionEvent
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Text
import coil.compose.AsyncImage
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.distinctUntilChanged
import android.net.Uri
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject

/** Stored outside an individual page so Back restores the user's exact position. */
internal class LibraryPosition(var index: Int = 0, var offset: Int = 0, var focus: String = "") {
    val tiles = mutableStateListOf<JSONObject>()
    var nextScreen by mutableStateOf("")
    var generation = ""
}

@Composable
internal fun MusicLibraryScreen(doc: JSONObject, p: Palette, positions: MutableMap<String, LibraryPosition>, onAction: (String, Any?) -> Unit) {
    val panel = doc.getJSONArray("panels").getJSONObject(0)
    val d = panel.getJSONObject("data")
    val page = doc.getString("id")
    val view = d.getString("view")
    val isTracks = view == "album"
    val position = positions.getOrPut(page) { LibraryPosition() }
    val grid = rememberLazyGridState(position.index, position.offset)
    val list = androidx.compose.foundation.lazy.rememberLazyListState(position.index, position.offset)
    val initial = remember(page) { FocusRequester() }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var dialog by remember { mutableStateOf<android.app.AlertDialog?>(null) }
    var focusAgain by remember { mutableStateOf(0) }
    val tiles = d.optJSONArray("tiles")
    val incoming = (0 until (tiles?.length() ?: 0)).map { tiles!!.getJSONObject(it) }
    if (position.tiles.isEmpty() || position.generation != d.optString("generation")) {
        position.tiles.clear(); position.tiles.addAll(incoming)
        position.nextScreen = d.optString("next_screen")
        position.generation = d.optString("generation")
    }
    val entries = position.tiles.toList()
    var loading by remember(page) { mutableStateOf(false) }
    var pageError by remember(page) { mutableStateOf(false) }
    val client = remember { OkHttpClient.Builder().callTimeout(20, java.util.concurrent.TimeUnit.SECONDS).build() }
    suspend fun loadMore() {
        if (loading || position.nextScreen.isBlank()) return
        loading = true
        val next = position.nextScreen
        val result = withContext(Dispatchers.IO) {
            runCatching {
                val prefs = context.getSharedPreferences("connection", 0)
                val request = Request.Builder().url((prefs.getString("backend", "") ?: "") + "/screen?screen_id=" + Uri.encode(next)).header("Authorization", "Bearer " + prefs.getString("token", "")).build()
                client.newCall(request).execute().use { response ->
                    check(response.isSuccessful)
                    JSONObject(response.body!!.string()).getJSONArray("panels").getJSONObject(0).getJSONObject("data")
                }
            }.getOrNull()
        }
        if (result != null && next == position.nextScreen) {
            val extra = result.getJSONArray("tiles")
            val ids = position.tiles.map { it.getString("id") }.toSet()
            for (i in 0 until extra.length()) if (extra.getJSONObject(i).getString("id") !in ids) position.tiles.add(extra.getJSONObject(i))
            position.nextScreen = result.optString("next_screen")
            pageError = false
        } else pageError = true
        loading = false
    }
    LaunchedEffect(page) {
        snapshotFlow { grid.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0 }.distinctUntilChanged().collect { last ->
            if (!isTracks && last >= position.tiles.size - 12 && !pageError) loadMore()
        }
    }
    LaunchedEffect(page, isTracks) {
        snapshotFlow { list.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0 }.distinctUntilChanged().collect { last ->
            if (isTracks && last >= position.tiles.size - 8 && !pageError) loadMore()
        }
    }
    val buttons = d.getJSONArray("buttons")
    val controls = (0 until buttons.length()).map { buttons.getJSONObject(it) }
    val secondary = d.optJSONArray("secondary_buttons")
    val subcontrols = (0 until (secondary?.length() ?: 0)).map { secondary!!.getJSONObject(it) }
    val letters = d.optJSONArray("alphabet")
    val alphabet = (0 until (letters?.length() ?: 0)).map { letters!!.getJSONObject(it) }
    fun dispatch(id: String, value: Any? = null) {
        if (isTracks) { position.index = list.firstVisibleItemIndex; position.offset = list.firstVisibleItemScrollOffset }
        else { position.index = grid.firstVisibleItemIndex; position.offset = grid.firstVisibleItemScrollOffset }
        onAction(id, value)
    }
    fun invoke(id: String) {
        if (id == "library:input") {
            if (dialog == null) dialog = showRemoteTextEntry(context, d.optString("search_title", "Search your music · Speak or type"), d.optString("query"), true) { phrase ->
                dialog = null
                if (phrase.isNotBlank()) dispatch("library:input", phrase)
                else focusAgain++
            }
        } else dispatch(id)
    }
    DisposableEffect(page) {
        onDispose {
            if (isTracks) { position.index = list.firstVisibleItemIndex; position.offset = list.firstVisibleItemScrollOffset }
            else { position.index = grid.firstVisibleItemIndex; position.offset = grid.firstVisibleItemScrollOffset }
            dialog?.setOnDismissListener(null); dialog?.dismiss()
        }
    }
    LaunchedEffect(page, focusAgain) { withFrameNanos {}; withFrameNanos {}; runCatching { initial.requestFocus() } }
    val restored = position.focus
    val focusExists = entries.any { it.optString("id") == restored } || (controls + subcontrols).any { it.optString("action_id") == restored }
    fun focusTarget(id: String, first: Boolean): Modifier = (if ((focusExists && id == restored) || (!focusExists && first)) Modifier.focusRequester(initial) else Modifier).onFocusChanged { if (it.isFocused) position.focus = id }
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            controls.forEachIndexed { i, button ->
                val id = button.getString("action_id")
                LibraryButton(button.getString("label"), p, focusTarget(id, i == 0), { invoke(id) })
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            subcontrols.forEach { button ->
                val id = button.getString("action_id")
                LibraryButton(button.getString("label"), p, focusTarget(id, false), { invoke(id) })
            }
        }
        if (d.optString("message").isNotBlank()) Text(d.getString("message"), color = p.warm, fontSize = 12.sp)
        if (d.optString("description").isNotBlank() && !isTracks) Text(d.getString("description"), color = p.muted, fontSize = 12.sp)
        Row(Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            if (alphabet.isNotEmpty()) {
                LazyColumn(Modifier.width(42.dp).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    itemsIndexed(alphabet) { _, letter ->
                        val jump = { dispatch(letter.getString("action_id")) }
                        LibraryButton(letter.getString("letter"), p, Modifier.fillMaxWidth().height(27.dp), jump)
                    }
                }
            }
            if (isTracks) {
                Column(Modifier.width(215.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Cover(d.optString("art_url"), p, Modifier.fillMaxWidth().aspectRatio(1f), preserveArtwork = d.optString("source") == "spotify")
                    Text(d.optString("description"), color = p.text, fontSize = 14.sp, lineHeight = 20.sp)
                    Text(d.optString("track_hint", "Select a song to play it on its own"), color = p.muted, fontSize = 11.sp)
                }
                LazyColumn(Modifier.weight(1f).fillMaxHeight(), state = list, verticalArrangement = Arrangement.spacedBy(6.dp), contentPadding = PaddingValues(8.dp)) {
                    itemsIndexed(entries, key = { _, it -> it.getString("id") }) { _, tile ->
                        val id = tile.getString("id")
                        Button(onClick = { invoke(tile.getString("action_id")) }, modifier = focusTarget(id, false).musicPointerClick { invoke(tile.getString("action_id")) }.fillMaxWidth(), scale = ButtonDefaults.scale(focusedScale = 1.015f), shape = ButtonDefaults.shape(RoundedCornerShape(10.dp)), colors = ButtonDefaults.colors(containerColor = p.panel.copy(alpha = .75f), contentColor = p.text, focusedContainerColor = p.accent, focusedContentColor = p.background)) {
                            Column(Modifier.fillMaxWidth().padding(5.dp)) {
                                Text(tile.getString("title"), fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(tile.optString("subtitle"), fontSize = 10.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                }
            } else {
                BoxWithConstraints(Modifier.weight(1f).fillMaxHeight()) {
                val tileHeight = (maxHeight - 16.dp - 12.dp) / 3
                LazyVerticalGrid(columns = GridCells.Fixed(if (view == "home") 3 else 8), state = grid, modifier = Modifier.fillMaxSize(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp), contentPadding = PaddingValues(8.dp)) {
                    items(entries.size, key = { entries[it].getString("id") }) { i ->
                        val tile = entries[i]
                        val id = tile.getString("id")
                        var focused by remember { mutableStateOf(false) }
                        Button(onClick = { invoke(tile.getString("action_id")) }, modifier = focusTarget(id, false).musicPointerClick { invoke(tile.getString("action_id")) }.fillMaxWidth().height(if (view == "home") tileHeight * 2 else tileHeight).onFocusChanged { focused = it.isFocused }, contentPadding = PaddingValues(0.dp), shape = ButtonDefaults.shape(RoundedCornerShape(13.dp)), scale = ButtonDefaults.scale(focusedScale = 1.035f), colors = ButtonDefaults.colors(containerColor = p.panel.copy(alpha = .75f), contentColor = p.text, focusedContainerColor = p.panel, focusedContentColor = p.text)) {
                            Column(Modifier.fillMaxWidth().border(if (focused) 2.dp else .5.dp, if (focused) p.accent else p.accent.copy(alpha = .12f), RoundedCornerShape(13.dp)).fillMaxHeight().padding(4.dp)) {
                                Cover(tile.optString("image_url"), p, Modifier.fillMaxWidth().weight(1f), tile.getString("title").take(1), preserveArtwork = d.optString("source") == "spotify")
                                Text(tile.getString("title"), modifier = Modifier.padding(top = 3.dp, start = 2.dp, end = 2.dp), fontSize = if (view == "home") 17.sp else 10.sp, lineHeight = 12.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(tile.optString("subtitle"), modifier = Modifier.padding(horizontal = 2.dp), fontSize = 8.sp, lineHeight = 10.sp, color = p.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                }
                }
            }
        }
        if (entries.isEmpty() && view != "home") Text(d.optString("empty_message").ifBlank { if (view == "search" && d.optString("query").isBlank()) "Choose Search phrase to use your voice remote" else "No music found" }, color = p.muted, fontSize = 14.sp)
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (d.optString("previous_action").isNotBlank()) LibraryButton("‹ Previous", p, Modifier, { invoke(d.getString("previous_action")) })
            if (position.nextScreen.isNotBlank()) LibraryButton(if (loading) "Loading…" else if (pageError) "Retry loading" else "More ›", p, Modifier, { scope.launch { loadMore() } })
            Text(d.optString("count_label").ifBlank { if (isTracks) "${d.optInt("total")} tracks" else "${if(entries.isEmpty())0 else d.optInt("offset")+1}–${d.optInt("offset")+entries.size} of ${d.optInt("total")}" }, color = p.muted, fontSize = 10.sp)
            Spacer(Modifier.weight(1f))
            Text(d.optString("now_playing"), modifier = Modifier.weight(3f), color = p.muted, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            LibraryButton("Ⅱ / ▶", p, Modifier, { invoke("library:pause") })
            LibraryButton("››", p, Modifier, { invoke("library:skip") })
        }
    }
}

@Composable private fun LibraryButton(label: String, p: Palette, modifier: Modifier, click: () -> Unit) {
    Button(onClick = click, modifier = modifier.musicPointerClick(click).widthIn(max = 260.dp).height(27.dp), contentPadding = PaddingValues(horizontal = 12.dp, vertical = 3.dp), scale = ButtonDefaults.scale(focusedScale = 1.025f), shape = ButtonDefaults.shape(RoundedCornerShape(9.dp)), colors = ButtonDefaults.colors(containerColor = p.accent.copy(alpha = .09f), contentColor = p.text, focusedContainerColor = p.accent, focusedContentColor = p.background)) {
        Text(label, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable private fun Cover(url: String, p: Palette, modifier: Modifier, letter: String = "♪", preserveArtwork: Boolean = false) {
    val context = LocalContext.current
    val request = remember(url) {
        val prefs = context.getSharedPreferences("connection", 0)
        coil.request.ImageRequest.Builder(context).data(if (url.startsWith("/artwork/")) (prefs.getString("backend", "") ?: "") + url else url).apply {
            if (url.startsWith("/artwork/")) addHeader("Authorization", "Bearer " + prefs.getString("token", ""))
        }.size(320).crossfade(false).build()
    }
    Box(modifier.clip(RoundedCornerShape(9.dp)).background(Brush.linearGradient(listOf(p.accent.copy(alpha = .2f), p.panel, p.warm.copy(alpha = .12f)))), contentAlignment = Alignment.Center) {
        Text(letter, fontSize = 42.sp, fontWeight = FontWeight.Light, color = p.accent.copy(alpha = .45f))
        if (url.isNotBlank()) AsyncImage(model = request, contentDescription = null, modifier = Modifier.fillMaxSize(), contentScale = if (preserveArtwork) ContentScale.Fit else ContentScale.Crop)
    }
}

/** TV Material uses remote activation; also consume a real pointer click once. */
private fun Modifier.musicPointerClick(click: () -> Unit): Modifier = pointerInteropFilter { event ->
    when (event.actionMasked) {
        MotionEvent.ACTION_DOWN -> true
        MotionEvent.ACTION_UP -> { click(); true }
        MotionEvent.ACTION_CANCEL, MotionEvent.ACTION_MOVE -> true
        else -> false
    }
}
