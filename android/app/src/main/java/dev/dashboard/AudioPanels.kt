@file:OptIn(androidx.compose.ui.ExperimentalComposeUiApi::class)
package dev.dashboard

import android.view.MotionEvent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.pointer.pointerInteropFilter
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Surface
import androidx.tv.material3.ClickableSurfaceDefaults
import androidx.tv.material3.Text
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Enter a box with OK; Back returns to box navigation without leaving the page. */
@Composable internal fun ControlBox(item:JSONObject,p:Palette,focus:Modifier,header: @Composable ()->Unit = {},content:@Composable ColumnScope.(Boolean,FocusRequester)->Unit){
 var entered by remember(item.optString("id")){mutableStateOf(false)}
 var focused by remember{mutableStateOf(false)}
 var returning by remember{mutableStateOf(false)}
 val card=remember{FocusRequester()};val first=remember{FocusRequester()}
 BackHandler(enabled=entered && focused){returning=true;entered=false}
 LaunchedEffect(entered){withFrameNanos{};withFrameNanos{};if(entered)runCatching{first.requestFocus()} else if(returning){runCatching{card.requestFocus()};returning=false}}
 LaunchedEffect(focused){if(!focused){delay(120);entered=false}}
 val shape=RoundedCornerShape(15.dp)
 Surface(onClick={entered=true},modifier=focus.focusRequester(card).onFocusChanged{focused=it.hasFocus}.focusProperties{canFocus=!entered}.fillMaxSize(),shape=ClickableSurfaceDefaults.shape(shape),scale=ClickableSurfaceDefaults.scale(focusedScale=1f),colors=ClickableSurfaceDefaults.colors(containerColor=p.panel,focusedContainerColor=p.panel)){
  Column(Modifier.fillMaxSize().background(Brush.linearGradient(listOf(p.panel,p.panel.copy(alpha=.8f)))).border(if(focused)1.3.dp else .6.dp, p.accent.copy(alpha=if(focused).9f else .15f),shape).padding(10.dp)){
   Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(4.dp),verticalAlignment=Alignment.CenterVertically){Text(item.optString("title").uppercase(),modifier=Modifier.weight(1f),fontSize=8.sp,letterSpacing=.7.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis);header();Text(if(entered)"BACK · EXIT" else "OK · ENTER",fontSize=6.sp,color=p.muted,maxLines=1)}
   Spacer(Modifier.height(5.dp));content(entered,first)
  }
 }
}

@Composable internal fun AudioControlsPanel(item:JSONObject,p:Palette,focus:Modifier,onAction:(String)->Unit){
 val data=item.optJSONObject("data") ?: JSONObject()
 val raw=data.optJSONArray("rows")
 ControlBox(item,p,focus,header={
  val value=if(data.has("volume_percent") && !data.isNull("volume_percent"))"${data.optInt("volume_percent")}%" else "—%"
  Text("VOL $value",fontSize=8.sp,color=if(data.optString("volume_status")=="ready")p.accent else p.muted,
   modifier=Modifier.background(p.accent.copy(alpha=.09f),RoundedCornerShape(5.dp)).padding(horizontal=6.dp,vertical=1.dp))
 }){entered,first->
  Column(Modifier.fillMaxSize(),verticalArrangement=Arrangement.spacedBy(3.dp)){
   for(i in 0 until (raw?.length() ?: 0)){
    val row=raw!!.getJSONArray(i)
    Row(Modifier.fillMaxWidth().weight(1f),horizontalArrangement=Arrangement.spacedBy(4.dp)){
     for(j in 0 until row.length()){
      val b=row.getJSONObject(j);val click={onAction(b.getString("id"))}
      Button(onClick=click,enabled=b.optBoolean("enabled",true),modifier=(if(i==0 && j==0)Modifier.focusRequester(first) else Modifier).focusProperties{canFocus=entered}.panelPointerClick{if(b.optBoolean("enabled",true))click()}.weight(1f).fillMaxHeight(),contentPadding=PaddingValues(horizontal=3.dp,vertical=0.dp),scale=ButtonDefaults.scale(focusedScale=1.025f),shape=ButtonDefaults.shape(RoundedCornerShape(7.dp)),colors=ButtonDefaults.colors(containerColor=if(b.optBoolean("selected"))p.accent else p.accent.copy(alpha=.07f),contentColor=if(b.optBoolean("selected"))p.background else p.text,focusedContainerColor=if(b.optBoolean("selected"))p.warm else p.accent,focusedContentColor=p.background)){
       Text(b.optString("glyph",b.optString("label")),modifier=Modifier.fillMaxWidth(),textAlign=TextAlign.Center,fontSize=if(item.optInt("height",100)<=100)9.sp else if(i==0)16.sp else 12.sp,maxLines=1,overflow=TextOverflow.Ellipsis)
      }
     }
    }
   }
  }
 }
}

@Composable internal fun MusicQueuePanel(item:JSONObject,p:Palette,focus:Modifier,onAction:(String)->Unit){
 val d=item.optJSONObject("data") ?: JSONObject();val raw=d.optJSONArray("items")
 val rows=(0 until (raw?.length() ?: 0)).map{raw!!.getJSONObject(it)}
 val current=rows.indexOfFirst{it.optBoolean("current")}.coerceAtLeast(0)
 val list=rememberLazyListState(current);val scope=rememberCoroutineScope()
 val requests=remember{mutableMapOf<Int,FocusRequester>()}
 ControlBox(item,p,focus){entered,first->
  LaunchedEffect(entered){if(entered && rows.isNotEmpty()){list.scrollToItem(current);withFrameNanos{};withFrameNanos{};runCatching{first.requestFocus()}}}
  Text("↑↓ Browse · OK Play · ≪≫ Page",fontSize=8.sp,color=p.muted)
  if(rows.isEmpty())Text(d.optString("note"),fontSize=10.sp,color=p.muted)
  LazyColumn(state=list,modifier=Modifier.weight(1f).fillMaxWidth().onPreviewKeyEvent{event->
   val key=event.nativeKeyEvent
   if(entered && key.action==0 && key.keyCode in listOf(89,90,92,93) && rows.isNotEmpty()){
    val target=(list.firstVisibleItemIndex+if(key.keyCode in listOf(90,93))12 else -12).coerceIn(0,rows.lastIndex)
    scope.launch{list.scrollToItem(target);withFrameNanos{};runCatching{requests[target]?.requestFocus()}};true
   }else false
  }){
   itemsIndexed(rows,key={i,row->row.optString("id").ifBlank{"position-$i"}}){i,row->
    val requester=if(i==current)first else remember{FocusRequester()}
    DisposableEffect(i,requester){requests[i]=requester;onDispose{requests.remove(i)}}
    val action=row.optString("action_id");val click={if(action.isNotBlank())onAction(action)}
    Button(onClick=click,modifier=Modifier.focusRequester(requester).focusProperties{canFocus=entered && action.isNotBlank()}.panelPointerClick(click).fillMaxWidth().height(24.dp),contentPadding=PaddingValues(horizontal=4.dp,vertical=0.dp),scale=ButtonDefaults.scale(focusedScale=1f),shape=ButtonDefaults.shape(RoundedCornerShape(5.dp)),colors=ButtonDefaults.colors(containerColor=if(row.optBoolean("current"))p.accent.copy(alpha=.13f) else p.panel.copy(alpha=0f),contentColor=p.text,focusedContainerColor=p.accent,focusedContentColor=p.background)){
     Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
      Text(if(row.optBoolean("current"))"▶" else "${row.optInt("position",i)+1}",fontSize=8.sp,modifier=Modifier.width(23.dp))
      Column(Modifier.weight(1f)){Text(row.optString("title"),fontSize=10.sp,lineHeight=12.sp,maxLines=1,overflow=TextOverflow.Ellipsis);Text(row.optString("subtitle"),fontSize=8.sp,lineHeight=10.sp,maxLines=1,overflow=TextOverflow.Ellipsis)}
      Text(row.optString("time"),fontSize=8.sp)
     }
    }
   }
  }
  if(d.optInt("total")>rows.size)Text("Showing ${d.optInt("start")+1}–${d.optInt("start")+rows.size} of ${d.optInt("total")}",fontSize=8.sp,color=p.muted)
 }
}

private fun Modifier.panelPointerClick(click:()->Unit):Modifier=pointerInteropFilter{event->when(event.actionMasked){MotionEvent.ACTION_DOWN->true;MotionEvent.ACTION_UP->{click();true};MotionEvent.ACTION_MOVE,MotionEvent.ACTION_CANCEL->true;else->false}}
