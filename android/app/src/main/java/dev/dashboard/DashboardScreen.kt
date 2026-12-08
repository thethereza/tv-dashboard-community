package dev.dashboard

import android.webkit.WebView
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.ui.graphics.asImageBitmap
import androidx.core.graphics.drawable.toBitmap
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Surface
import androidx.tv.material3.ClickableSurfaceDefaults
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.common.MediaItem
import androidx.media3.ui.compose.PlayerSurface
import androidx.media3.ui.compose.SURFACE_TYPE_TEXTURE_VIEW
import coil.compose.AsyncImage
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.focusable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.LinearEasing
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.input.key.onPreviewKeyEvent
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONObject
import kotlin.math.cos
import kotlin.math.sin

@Composable internal fun dashboardImage(url:String):Any {
 val context=androidx.compose.ui.platform.LocalContext.current
 return remember(url){
  if(url.startsWith("/artwork/")){
   val prefs=context.getSharedPreferences("connection",0)
   coil.request.ImageRequest.Builder(context).data((prefs.getString("backend","") ?: "").trimEnd('/')+url).addHeader("Authorization","Bearer "+prefs.getString("token","")).build()
  }else url
 }
}

internal data class Palette(val background:Color,val panel:Color,val accent:Color,val text:Color,val muted:Color,val warm:Color)
private fun color(value:String,fallback:String)=runCatching{Color(android.graphics.Color.parseColor(value))}.getOrElse{Color(android.graphics.Color.parseColor(fallback))}
@Composable private fun Label(text:String,p:Palette)=Text(text,fontSize=9.sp,lineHeight=12.sp,letterSpacing=1.6.sp,fontWeight=FontWeight.Medium,color=p.muted,maxLines=1)
@Composable private fun Copy(text:String,p:Palette,size:Int=14,strong:Boolean=false,modifier:Modifier=Modifier)=Text(text,modifier=modifier,fontSize=size.sp,fontWeight=if(strong) FontWeight.Medium else FontWeight.Normal,color=p.text,maxLines=2,overflow=TextOverflow.Ellipsis)

@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
@Composable
fun DashboardScreen(
 doc:JSONObject?, status:String, onRetry:(()->Unit)?=null,
 onRemoteKey:((android.view.KeyEvent)->Unit)?=null, onValueAction:((String,Any?)->Unit)?=null,
 onScreensaver:(()->Unit)?=null, overVideo:Boolean=false, onBack:(()->Unit)?=null,
 onAction:(String)->Unit,
){
 MaterialTheme {
  val theme=doc?.optJSONObject("theme")
  val t=remember(theme, overVideo){
   if(overVideo) JSONObject(theme?.toString() ?: "{}").put("panelOpacity", .68) else theme ?: JSONObject()
  }
  val p=Palette(color(t.optString("background"),"#080F1B"),color(t.optString("panel"),"#112033"),color(t.optString("accent"),"#8BD7E8"),color(t.optString("text"),"#F0F4F7"),color(t.optString("muted"),"#8299AD"),color(t.optString("warm"),"#F1CB91"))
  val libraryPositions=remember{mutableMapOf<String,LibraryPosition>()}
  val first=remember{FocusRequester()}
  val chatEntry=remember{FocusRequester()}
  val weatherEntry=remember{FocusRequester()}
  var returnPanel by remember{mutableStateOf("apps")}
  val dispatch:(String)->Unit={id->if(doc?.optString("id")=="home") returnPanel=panelsIdForAction(doc,id);onAction(id)}
  val inspection=androidx.compose.ui.platform.LocalInspectionMode.current
  val raw=doc?.optJSONArray("panels")
  val panels=(0 until (raw?.length() ?: 0)).map{raw!!.getJSONObject(it)}.filter{it.optBoolean("visible",true)}
  val grid=key(doc?.optString("id")){rememberLazyGridState()}
  val detail=doc?.optBoolean("detail")==true
  Box(Modifier.fillMaxSize().onPreviewKeyEvent{onRemoteKey?.invoke(it.nativeKeyEvent);false}) {
   if(overVideo || doc?.optString("background")!="transparent") {
    Canvas(Modifier.fillMaxSize()){
     drawRect(if(overVideo) p.background.copy(alpha=.52f) else p.background)
     drawRect(Brush.radialGradient(listOf(p.accent.copy(alpha=.085f),Color.Transparent),center=Offset(size.width*.15f,size.height*.15f),radius=size.width*.7f))
     drawRect(Brush.radialGradient(listOf(Color(0xFF7760A1).copy(alpha=.065f),Color.Transparent),center=Offset(size.width*.92f,size.height*.8f),radius=size.width*.55f))
    }
   }
   Column(Modifier.fillMaxSize().padding(horizontal=32.dp,vertical=22.dp)) {
    Row(Modifier.fillMaxWidth().height(44.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
     Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(14.dp)){
      if(onBack!=null) Button(onClick=onBack,modifier=Modifier.saverPointerClick(onBack)){Text("Back")}
      Canvas(Modifier.size(25.dp)){val s=size.width*.39f;for(x in 0..1)for(y in 0..1)drawRoundRect(p.accent.copy(alpha=if(x==y) 1f else .32f),Offset(x*(s+4.dp.toPx()),y*(s+4.dp.toPx())),androidx.compose.ui.geometry.Size(s,s),androidx.compose.ui.geometry.CornerRadius(3.dp.toPx()))}
      Column{Text(doc?.optString("title") ?: "Welcome home",fontSize=24.sp,lineHeight=28.sp,letterSpacing=(-.7).sp,fontWeight=FontWeight.Light,color=p.text);Text(doc?.optString("subtitle") ?: "Connect your personal dashboard",fontSize=11.sp,color=p.muted)}
     }
     Column(horizontalAlignment=Alignment.End){Text(doc?.optString("clock") ?: "",fontSize=27.sp,fontWeight=FontWeight.Light,color=p.text);Label(doc?.optString("badge") ?: "",p)}
    }
    Spacer(Modifier.height(12.dp))
    if(doc==null && onRetry!=null){Copy(status,p);Spacer(Modifier.height(12.dp));Button(onClick=onRetry,modifier=Modifier.focusRequester(first)){Text("Retry connection")}}
    if(doc!=null && (status.startsWith("Offline") || status.contains("failed"))) Text(status,fontSize=11.sp,color=p.warm)
    if(panels.firstOrNull()?.optString("type")=="music_library" && doc!=null) {
     key(doc.getString("id")){MusicLibraryScreen(doc,p,libraryPositions){id,value->if(onValueAction!=null)onValueAction(id,value) else dispatch(id)}}
    } else if(doc?.optString("id")=="music" && panels.any{it.optString("type")=="music_player"}) {
     Column(Modifier.fillMaxWidth().weight(1f),verticalArrangement=Arrangement.spacedBy(10.dp)){
      Row(Modifier.fillMaxWidth().weight(1f),horizontalArrangement=Arrangement.spacedBy(12.dp)){
       Column(Modifier.weight(1f).fillMaxHeight(),verticalArrangement=Arrangement.spacedBy(10.dp)){
        panels.filter{it.optString("type")=="music_player"}.forEachIndexed{i,player->
         Box(Modifier.weight(1f)){MusicPlayerPanel(player,p,if(i==0)Modifier.focusRequester(first) else Modifier,dispatch)}
        }
       }
       panels.firstOrNull{it.optString("type")=="music_queue"}?.let{queue->Box(Modifier.weight(1f).fillMaxHeight()){PanelTile(queue,p,t,Modifier,true,dispatch,true)}}
      }
      panels.firstOrNull{it.optString("id")=="music.controls"}?.let{controls->Box(Modifier.align(Alignment.CenterHorizontally).widthIn(max=620.dp).fillMaxWidth().height(64.dp)){PanelTile(controls,p,t,Modifier,true,dispatch,true)}}
     }
    } else if(doc?.optString("id")=="music" && panels.any{it.optString("id")=="music.controls"}) {
     val player=panels.first{it.optString("id")=="music"}
     val controls=panels.first{it.optString("id")=="music.controls"}
     val queue=panels.first{it.optString("id")=="music.queue"}
     Row(Modifier.fillMaxWidth().weight(1f),horizontalArrangement=Arrangement.spacedBy(12.dp)){
      Column(Modifier.weight(1f).fillMaxHeight(),verticalArrangement=Arrangement.spacedBy(10.dp)){
       Box(Modifier.weight(1.65f)){PanelTile(player,p,t,Modifier,true,dispatch,true)}
       Box(Modifier.weight(1f)){PanelTile(controls,p,t,Modifier,true,dispatch,true)}
      }
      Box(Modifier.weight(1f).fillMaxHeight()){PanelTile(queue,p,t,Modifier,true,dispatch,true)}
     }
    } else if(doc?.optString("layout")=="columns") {
     val main=panels.filter{it.optString("region","main")=="main"}
     val sensors=panels.firstOrNull{it.optString("type")=="sensor_trends"}
     val rail=panels.filter{it.optString("region")=="rail" && it!==sensors}
     val docks=panels.filter{it.optString("region")=="dock"}
     val showChat=doc.optString("id")=="home" && rail.none{it.optString("id")=="email" || it.optString("type")=="email"}
     val showDocks: @Composable () -> Unit = {
      docks.forEachIndexed{i,item->Dock(item,p,if((item.optString("id")==returnPanel || (main.isEmpty() && rail.isEmpty())) && i==0)Modifier.focusRequester(first) else Modifier,dispatch,if(i==0)onScreensaver else null)}
      if(docks.isNotEmpty()) Spacer(Modifier.height(12.dp))
     }
     if(sensors==null) showDocks()
     Row(Modifier.fillMaxWidth().weight(1f),horizontalArrangement=Arrangement.spacedBy(12.dp)){
      if(main.isNotEmpty() || (sensors!=null && docks.isNotEmpty())) {
       Column(Modifier.weight(doc.optDouble("main_weight",2.0).toFloat()).fillMaxHeight()){
        if(sensors!=null) showDocks()
        LazyVerticalGrid(state=grid,columns=GridCells.Fixed(6),modifier=Modifier.weight(1f).fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(10.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
         items(main.size,key={main[it].getString("id")},span={GridItemSpan(main[it].optInt("span",2).coerceIn(1,6))}){i->PanelTile(main[i],p,t,(if(main[i].optString("id")==returnPanel || (panels.none{it.optString("id")==returnPanel} && i==0))Modifier.focusRequester(first) else Modifier).then(if(showChat && main[i].optString("id")=="weather")Modifier.focusRequester(weatherEntry).focusProperties{right=chatEntry} else Modifier),detail,dispatch)}
        }
       }
      }
      Column(Modifier.weight(1f).fillMaxHeight(),verticalArrangement=Arrangement.spacedBy(10.dp)){
       if(sensors!=null) SensorTrends(sensors,p,t,Modifier.fillMaxWidth().height(AppDockHeight * 2))
       if(showChat) { Box(Modifier.weight(1f)){ChatPanel(chatEntry,weatherEntry)} }
       rail.forEachIndexed{i,item->Box(Modifier.weight(item.optInt("height",356).toFloat())){PanelTile(item,p,t,if(item.optString("id")==returnPanel || (main.isEmpty() && i==0))Modifier.focusRequester(first) else Modifier,detail,dispatch,true)}}
      }
     }
    } else {
     LazyVerticalGrid(state=grid,columns=GridCells.Fixed(doc?.optInt("columns",6)?.coerceIn(1,6) ?: 6),horizontalArrangement=Arrangement.spacedBy(12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
      items(panels.size,key={panels[it].getString("id")},span={GridItemSpan(panels[it].optInt("span",2).coerceIn(1,maxLineSpan))}){i->PanelTile(panels[i],p,t,if(i==0)Modifier.focusRequester(first) else Modifier,detail,dispatch)}
     }
    }
    LaunchedEffect(doc?.optString("id")){if(!inspection && panels.none{it.optString("type")=="music_library"} && !panels.any{hasInnerFocus(it,detail)} && (panels.isNotEmpty() || (doc==null && onRetry!=null))) {withFrameNanos{};first.requestFocus()}}
   }
  }
 }
}


@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
@Composable private fun PanelTile(item:JSONObject,p:Palette,t:JSONObject,focus:Modifier,detail:Boolean,onAction:(String)->Unit,stretch:Boolean=false){
      if(item.optString("type")=="audio_controls") AudioControlsPanel(item,p,focus.then(if(stretch)Modifier.fillMaxSize() else Modifier.fillMaxWidth().height(item.optInt("height",100).dp)),onAction)
      else if(item.optString("type")=="music_queue") MusicQueuePanel(item,p,focus.then(if(stretch)Modifier.fillMaxSize() else Modifier.fillMaxWidth().height(item.optInt("height",440).dp)),onAction)
      else if(item.optString("type")=="apps") Dock(item,p,focus,onAction)
      else {
       var focused by remember(item.getString("id")){mutableStateOf(false)}
       val cardFocus=remember(item.getString("id")){FocusRequester()}
       val controlFocus=remember(item.getString("id")){FocusRequester()}
       val inner=hasInnerFocus(item,detail)
       LaunchedEffect(item.optString("id"),inner){if(inner){withFrameNanos{};controlFocus.requestFocus()}}
       val edge by animateFloatAsState(if(focused) .9f else .13f,label="panel edge")
       val shape=RoundedCornerShape(t.optInt("cornerRadius",18).dp)
       Surface(onClick={onAction(item.getString("action_id"))},modifier=focus.focusRequester(cardFocus).focusProperties{canFocus=!inner}.onFocusChanged{focused=it.hasFocus}.then(if(stretch)Modifier.fillMaxSize() else Modifier.fillMaxWidth().height(item.optInt("height",166).dp)),shape=ClickableSurfaceDefaults.shape(shape),scale=ClickableSurfaceDefaults.scale(focusedScale=if(detail)1f else 1.018f),colors=ClickableSurfaceDefaults.colors(containerColor=Color.Transparent,focusedContainerColor=Color.Transparent)){
        Box(Modifier.fillMaxSize().shadow(if(focused) 12.dp else 0.dp,shape,ambientColor=p.accent.copy(alpha=.2f),spotColor=p.accent.copy(alpha=.15f)).clip(shape).background(Brush.linearGradient(listOf(p.panel.copy(alpha=t.optDouble("panelOpacity",.94).toFloat()),p.panel.copy(alpha=t.optDouble("panelOpacity",.94).toFloat()*.76f)))).border(if(focused) 1.3.dp else .65.dp,p.accent.copy(alpha=edge),shape)){
         when(item.optString("type")){
          "list"->ContentList(item,p,onAction,controlFocus)
          "email_detail"->EmailDetail(item,p,controlFocus)
          "weather"->Weather(item,p)
          "agenda"->Agenda(item,p)
          "email"->Inbox(item,p)
          "music"->Music(item,p,onAction,controlFocus,cardFocus)
          "camera"->Camera(item,p,detail)
          "news"->News(item,p,focused)
          "facts"->Facts(item,p)
          "chart"->Chart(item,p)
          "article"->Article(item,p)
          else->Column(Modifier.padding(18.dp)){Label(item.optString("title").uppercase(),p);Spacer(Modifier.height(14.dp));Copy(item.optString("body"),p,18);if(detail && item.optString("type")=="html") Html(item)}
         }
        }
       }
      }
}

@Composable private fun Weather(item:JSONObject,p:Palette){
 val d=item.optJSONObject("data") ?: JSONObject()
 if(d.optBoolean("compact")){
  Row(Modifier.fillMaxSize()){
   EnvironmentalReadings(d.optJSONObject("environment") ?: JSONObject(),p,Modifier.width(120.dp).fillMaxHeight())
   Box(Modifier.width(.5.dp).fillMaxHeight().padding(vertical=10.dp).background(p.accent.copy(alpha=.15f)))
   Box(Modifier.weight(1f)){CompactWeather(item,p)}
  };return
 }
 Column(Modifier.fillMaxSize().padding(17.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label(d.optString("eyebrow","WEATHER"),p);Text(d.optString("condition"),fontSize=10.sp,color=p.warm)}
  Row(Modifier.weight(1f).fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
   Row(verticalAlignment=Alignment.Top){Text(item.optString("temperature"),fontSize=(if(d.optBoolean("expanded"))76 else 57).sp,fontWeight=FontWeight.Light,letterSpacing=(-4).sp,color=p.text);Text(d.optString("unit"),Modifier.padding(top=13.dp,start=5.dp),fontSize=12.sp,color=p.muted)}
   WeatherSymbol(d.optString("icon","cloud"),p,Modifier.size(if(d.optBoolean("expanded"))110.dp else 85.dp))
  }
  val forecast=d.optJSONArray("forecast")
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){for(i in 0 until (forecast?.length() ?: 0)){val day=forecast!!.getJSONObject(i);Column(horizontalAlignment=Alignment.CenterHorizontally){Text(day.optString("label"),fontSize=9.sp,color=p.muted);Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(4.dp)){TinyWeather(day.optString("icon"),p);Text(day.optString("value"),fontSize=12.sp,color=p.text)}}}}
 }
}

@Composable private fun WeatherArt(p:Palette,modifier:Modifier){Canvas(modifier){
    val c=Offset(size.width*.52f,size.height*.47f);val r=size.minDimension*.23f
    drawCircle(Brush.radialGradient(listOf(p.warm.copy(alpha=.18f),Color.Transparent),c,r*2.5f),r*2.5f,c)
    for(i in 0..11){val a=i*Math.PI/6;drawLine(p.warm.copy(alpha=.5f),c+Offset(cos(a).toFloat()*r*1.5f,sin(a).toFloat()*r*1.5f),c+Offset(cos(a).toFloat()*r*1.77f,sin(a).toFloat()*r*1.77f),1.2.dp.toPx())}
    drawCircle(Brush.linearGradient(listOf(Color(0xFFFFE4B0),p.warm)),r,c)
    drawCircle(Color(0xFFB8D2DD),r*.65f,c+Offset(r*.7f,r*.75f));drawCircle(Color(0xFFB8D2DD),r*.46f,c+Offset(r*1.4f,r*.95f));drawRoundRect(Color(0xFFB8D2DD),c+Offset(r*.35f,r*.8f),androidx.compose.ui.geometry.Size(r*1.5f,r*.65f),androidx.compose.ui.geometry.CornerRadius(r*.3f))
}}
@Composable private fun EnvironmentIcon(kind:String,tint:Color){Canvas(Modifier.size(10.dp)){
 val path=Path()
 if(kind=="drop"){
  path.moveTo(size.width*.5f,0f)
  path.cubicTo(size.width*.35f,size.height*.35f,size.width*.1f,size.height*.45f,size.width*.1f,size.height*.65f)
  path.cubicTo(size.width*.1f,size.height*1.1f,size.width*.9f,size.height*1.1f,size.width*.9f,size.height*.65f)
  path.cubicTo(size.width*.9f,size.height*.45f,size.width*.65f,size.height*.35f,size.width*.5f,0f)
 }else{
  path.moveTo(size.width*.2f,size.height*.8f)
  path.cubicTo(0f,size.height*.2f,size.width*.5f,size.height*.1f,size.width*.95f,0f)
  path.cubicTo(size.width*.9f,size.height*.6f,size.width*.7f,size.height*.95f,size.width*.2f,size.height*.8f)
  path.moveTo(size.width*.1f,size.height*.95f);path.lineTo(size.width*.6f,size.height*.4f)
 }
 drawPath(path,tint,style=androidx.compose.ui.graphics.drawscope.Stroke(1.dp.toPx()))
}}

@Composable private fun EnvironmentalReadings(d:JSONObject,p:Palette,modifier:Modifier){
 fun reading(key:String):String {val row=d.optJSONObject(key);return row?.optString("value","—") ?: "—"}
 val unit=d.optJSONObject("temperature")?.optString("unit","") ?: ""
 Column(modifier.padding(horizontal=9.dp,vertical=5.dp),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.Center){
  Canvas(Modifier.size(10.dp)){
   val c=Offset(size.width*.5f,size.height*.72f)
   drawCircle(p.warm,size.width*.16f,c,style=androidx.compose.ui.graphics.drawscope.Stroke(1.dp.toPx()))
   drawLine(p.warm,Offset(c.x,size.height*.13f),c,1.5.dp.toPx())
  }
  Text("Temperature",fontSize=7.sp,lineHeight=9.sp,color=p.muted)
  Text(reading("temperature")+unit,fontSize=27.sp,lineHeight=30.sp,fontWeight=FontWeight.SemiBold,letterSpacing=(-1).sp,color=p.text)
  Box(Modifier.fillMaxWidth().padding(vertical=3.dp).height(.5.dp).background(p.muted.copy(alpha=.35f)))
  Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
   Column(Modifier.weight(1f),horizontalAlignment=Alignment.CenterHorizontally){
    EnvironmentIcon("drop",p.accent)
    Text("Humidity",fontSize=7.sp,lineHeight=9.sp,color=p.muted)
    Text(reading("humidity")+if(reading("humidity")=="—")"" else "%",fontSize=14.sp,lineHeight=17.sp,fontWeight=FontWeight.Medium,color=p.text)
   }
   Box(Modifier.width(.5.dp).height(28.dp).background(p.muted.copy(alpha=.3f)))
   Column(Modifier.weight(1f),horizontalAlignment=Alignment.CenterHorizontally){
    EnvironmentIcon("leaf",Color(0xFF83EFA9))
    Text("AQI",fontSize=7.sp,lineHeight=9.sp,color=p.muted)
    Text(reading("aqi"),fontSize=14.sp,lineHeight=17.sp,fontWeight=FontWeight.Medium,color=p.text)
   }
  }
 }
}

@Composable private fun CompactWeather(item:JSONObject,p:Palette){
 val d=item.optJSONObject("data") ?: JSONObject();val hours=d.optJSONArray("forecast");val week=d.optJSONArray("weekly")
 Column(Modifier.fillMaxSize().padding(horizontal=14.dp,vertical=9.dp)){
  Row(Modifier.fillMaxWidth().weight(1f),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)){
   Column(Modifier.width(75.dp)){Label("WEATHER",p);Row(verticalAlignment=Alignment.Bottom){Text(item.optString("temperature"),fontSize=32.sp,lineHeight=35.sp,fontWeight=FontWeight.Light,letterSpacing=(-2).sp,color=p.text);Text(d.optString("unit"),Modifier.padding(bottom=4.dp,start=5.dp),fontSize=9.sp,color=p.muted)}}
   WeatherSymbol(d.optString("icon","cloud"),p,Modifier.size(38.dp))
   Column(Modifier.weight(1f)){Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text(d.optString("condition"),fontSize=9.sp,lineHeight=11.sp,color=p.warm);Text(d.optString("rain_source","RAIN · CHANCE / AMOUNT"),fontSize=7.sp,lineHeight=11.sp,color=p.muted)};Spacer(Modifier.height(3.dp));Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){for(i in 0 until minOf(4,hours?.length() ?: 0)){val h=hours!!.getJSONObject(i);Column(horizontalAlignment=Alignment.CenterHorizontally){Text(h.optString("label"),fontSize=8.sp,lineHeight=10.sp,color=p.muted);Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(3.dp)){TinyWeather(h.optString("icon"),p);Text(h.optString("value"),fontSize=11.sp,lineHeight=13.sp,color=p.text)};Text(h.optString("precipitation"),fontSize=7.sp,lineHeight=10.sp,color=p.accent)}}}}
  }
  Spacer(Modifier.height(5.dp));Box(Modifier.fillMaxWidth().height(.5.dp).background(p.accent.copy(alpha=.12f)));Spacer(Modifier.height(6.dp))
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){for(i in 0 until (week?.length() ?: 0)){val day=week!!.getJSONObject(i);Column(horizontalAlignment=Alignment.CenterHorizontally){Text(day.optString("label"),fontSize=7.sp,lineHeight=9.sp,color=p.muted);Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(3.dp)){TinyWeather(day.optString("icon"),p);Text(day.optString("high"),fontSize=9.sp,lineHeight=11.sp,color=p.text);Text(day.optString("low"),fontSize=8.sp,lineHeight=11.sp,color=p.muted)}}}}
 }
}

@Composable private fun TinyWeather(icon:String,p:Palette){Canvas(Modifier.size(11.dp)){
 val c=Offset(size.width*.5f,size.height*.5f);val r=size.width*.28f
 when(icon){
  "sun"->{drawCircle(p.warm,r,c);for(i in 0..7){val a=i*Math.PI/4;drawLine(p.warm.copy(alpha=.6f),c+Offset(cos(a).toFloat()*r*1.4f,sin(a).toFloat()*r*1.4f),c+Offset(cos(a).toFloat()*r*1.8f,sin(a).toFloat()*r*1.8f),.6.dp.toPx())}}
  "moon"->{drawCircle(p.muted,r*1.3f,c);drawCircle(p.panel,r*1.2f,c+Offset(r*.75f,-r*.4f))}
  else->{drawCircle(p.muted,r,c+Offset(-r*.5f,0f));drawCircle(p.muted,r*.8f,c+Offset(r*.6f,r*.3f));drawRoundRect(p.muted,Offset(c.x-r*1.3f,c.y),androidx.compose.ui.geometry.Size(r*2.8f,r),androidx.compose.ui.geometry.CornerRadius(r*.5f))}
 }
}}

@Composable private fun Agenda(item:JSONObject,p:Palette){
 val d=item.optJSONObject("data") ?: JSONObject();val rows=d.optJSONArray("items")
 if(item.optString("id")=="music.queue"){
  val queueState=rememberLazyListState();val queueScope=rememberCoroutineScope()
  val queueStep=with(LocalDensity.current){69.dp.toPx()}
  Column(Modifier.fillMaxSize().padding(12.dp)){
   Label("UP NEXT",p);Spacer(Modifier.height(7.dp))
   LazyColumn(Modifier.fillMaxSize().onPreviewKeyEvent{event ->
    val key=event.nativeKeyEvent
    if(key.action==android.view.KeyEvent.ACTION_DOWN && key.keyCode in listOf(19,20)){
     queueScope.launch{queueState.animateScrollBy(if(key.keyCode==20)queueStep else -queueStep)};true
    }else false
   }.focusable(),state=queueState){
    items(rows?.length() ?: 0){i ->
     val row=rows!!.getJSONObject(i)
     Row(Modifier.fillMaxWidth().height(23.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(7.dp)){
      Text("${i+1}",fontSize=8.sp,color=p.accent,modifier=Modifier.width(22.dp))
      Column(Modifier.weight(1f)){
       Text(row.optString("title"),fontSize=10.sp,lineHeight=12.sp,color=p.text,maxLines=1,overflow=TextOverflow.Ellipsis)
       Text(row.optString("subtitle"),fontSize=8.sp,lineHeight=10.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis)
      }
      Text(row.optString("time"),fontSize=8.sp,color=p.muted)
     }
    }
   }
  }
  return
 }
 if(d.optBoolean("week")){WeekAgenda(item,p);return}
 Column(Modifier.fillMaxSize().padding(17.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label(item.optString("title").uppercase(),p);Text(d.optString("count"),fontSize=10.sp,color=p.accent)}
  Spacer(Modifier.height(17.dp))
  for(i in 0 until (rows?.length() ?: 0)){
   val row=rows!!.getJSONObject(i)
   Row(Modifier.padding(bottom=15.dp),horizontalArrangement=Arrangement.spacedBy(12.dp)){
    Column(Modifier.width(51.dp)){Text(row.optString("time"),fontSize=14.sp,color=if(i==0)p.accent else p.muted);Text(row.optString("day"),fontSize=8.sp,color=p.muted)}
    Box(Modifier.width(2.dp).height(31.dp).background(if(i==0)p.accent.copy(alpha=.75f) else p.muted.copy(alpha=.25f)))
    Column{Copy(row.optString("title"),p,14,true);Text(row.optString("subtitle"),fontSize=10.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis)}
   }
  }
 }
}

@Composable private fun WeekAgenda(item:JSONObject,p:Palette){
 val d=item.optJSONObject("data") ?: JSONObject();val rows=d.optJSONArray("items")
 Column(Modifier.fillMaxSize().padding(12.dp)){
  Row(Modifier.fillMaxWidth().height(12.dp),horizontalArrangement=Arrangement.SpaceBetween){Label(item.optString("title").uppercase(),p);Text(d.optString("count"),fontSize=9.sp,lineHeight=12.sp,color=p.accent)}
  Spacer(Modifier.height(6.dp))
  if((rows?.length() ?: 0)==0)Text(d.optString("empty","No upcoming events"),Modifier.padding(top=12.dp),fontSize=11.sp,color=p.muted)
  for(i in 0 until (rows?.length() ?: 0)){val row=rows!!.getJSONObject(i);Row(Modifier.fillMaxWidth().height(d.optInt("row_height",16).dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
   Text(row.optString("day"),modifier=Modifier.width(43.dp),fontSize=9.sp,lineHeight=12.sp,color=if(i==0)p.accent else p.muted,maxLines=1)
   Box(Modifier.width(2.dp).height(7.dp).background(if(i==0)p.accent else p.muted.copy(alpha=.25f)))
   Text(row.optString("title"),modifier=Modifier.weight(1f),fontSize=11.sp,lineHeight=14.sp,color=p.text,maxLines=1,overflow=TextOverflow.Ellipsis)
   Text(row.optString("time"),fontSize=10.sp,lineHeight=14.sp,color=p.muted,maxLines=1)
  }}
 }
}
@Composable private fun AttentionRail(item:JSONObject,p:Palette){
 val d=item.optJSONObject("data") ?: JSONObject();val raw=d.optJSONArray("items");val rows=(0 until (raw?.length() ?: 0)).map{raw!!.getJSONObject(it)}
 val state=rememberLazyListState()
 LaunchedEffect(rows.firstOrNull()?.optString("key")){state.scrollToItem(0)}
 Column(Modifier.fillMaxSize().padding(12.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){Label(item.optString("title").uppercase(),p);Text(d.optString("count"),fontSize=9.sp,color=p.accent)}
  Spacer(Modifier.height(8.dp))
  if(rows.isEmpty())Text(d.optString("empty","No actionable emails"),fontSize=10.sp,color=p.muted)
  LazyColumn(state=state,modifier=Modifier.weight(1f)){
   itemsIndexed(rows,key={i,row->row.optString("key",i.toString())}){_,row->
    Column(Modifier.fillMaxWidth().height(27.dp)){
     Text(row.optString("title"),fontSize=10.sp,lineHeight=12.sp,fontWeight=FontWeight.Medium,color=p.text,maxLines=1,overflow=TextOverflow.Ellipsis)
     Text(row.optString("subtitle"),fontSize=8.sp,lineHeight=10.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis)
     Spacer(Modifier.weight(1f));Box(Modifier.fillMaxWidth().height(.5.dp).background(p.muted.copy(alpha=.08f)))
    }
   }
  }
 }
}

@Composable private fun Inbox(item:JSONObject,p:Palette){
 if(item.optJSONObject("data")?.optBoolean("rail")==true){AttentionRail(item,p);return}
 val d=item.optJSONObject("data") ?: JSONObject();val rows=d.optJSONArray("items")
 Column(Modifier.fillMaxSize().padding(17.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label(item.optString("title").uppercase(),p);Box(Modifier.clip(RoundedCornerShape(5.dp)).background(p.accent.copy(alpha=.12f)).padding(horizontal=6.dp,vertical=2.dp)){Text(d.optString("count"),fontSize=9.sp,color=p.accent)}}
  Spacer(Modifier.height(14.dp))
  for(i in 0 until (rows?.length() ?: 0)){
   val row=rows!!.getJSONObject(i)
   Row(Modifier.padding(bottom=13.dp),horizontalArrangement=Arrangement.spacedBy(10.dp),verticalAlignment=Alignment.CenterVertically){
    Box(Modifier.size(27.dp).clip(RoundedCornerShape(9.dp)).background(p.accent.copy(alpha=if(i==0).12f else .06f)),contentAlignment=Alignment.Center){Text(row.optString("glyph"),fontSize=11.sp,color=if(i==0)p.accent else p.muted)}
    Column{Copy(row.optString("title"),p,13,true);Text(row.optString("subtitle"),fontSize=10.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis)}
   }
  }
 }
}

internal data class Playback(val progress:Float,val position:String,val compact:String)
@Composable internal fun playback(d:JSONObject):Playback{
 val base=d.optDouble("position_seconds",0.0)
 val duration=d.optDouble("duration_seconds",0.0)
 val playing=d.optBoolean("playing")
 val clock=remember{PlaybackClock()}
 var tick by remember{mutableLongStateOf(android.os.SystemClock.elapsedRealtime())}
 LaunchedEffect(playing){if(playing)while(true){delay(100);tick=android.os.SystemClock.elapsedRealtime()}}
 if(!d.has("position_seconds"))return Playback(d.optDouble("progress").toFloat().coerceIn(0f,1f),d.optString("position"),d.optString("compact_position"))
 val now=maxOf(tick,android.os.SystemClock.elapsedRealtime())
 val track=listOf(d.optString("source"),d.optString("source_label"),d.optString("title"),d.optString("artist"),d.optString("album"),duration.toString()).joinToString("|")
 clock.observe(track,d.optString("sampled_at"),base,playing,now)
 val elapsed=clock.position(now).coerceIn(0.0,duration.coerceAtLeast(base))
 fun time(value:Double):String{val seconds=value.toInt().coerceAtLeast(0);return "${seconds/60}:"+"${seconds%60}".padStart(2,'0')}
 val suffix=d.optString("compact_position").substringAfter(" · ","")
 return Playback(if(duration>0)(elapsed/duration).toFloat().coerceIn(0f,1f) else 0f,time(elapsed)+" / "+time(duration),time(elapsed)+if(suffix.isBlank())"" else " · "+suffix)
}

@Composable private fun Music(item:JSONObject,p:Palette,onAction:(String)->Unit,firstControl:FocusRequester,parentFocus:FocusRequester){
 val d=item.optJSONObject("data") ?: JSONObject()
 val timing=playback(d)
 val browseFocus=remember{FocusRequester()};val transportFocus=remember{FocusRequester()}
 if(d.optBoolean("compact")){CompactMusic(item,p,onAction,firstControl,parentFocus);return}
 Column(Modifier.fillMaxSize().padding(17.dp)){
  Label(item.optString("title").uppercase(),p);Spacer(Modifier.height(8.dp))
  val sources=d.optJSONArray("sources")
  if(sources!=null){Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(5.dp)){for(i in 0 until sources.length()){val source=sources.getJSONObject(i);Button(onClick={onAction(source.getString("id"))},modifier=(if(i==0)Modifier.focusRequester(firstControl) else Modifier).focusProperties{down=if(d.optString("browse_action").isNotBlank())browseFocus else FocusRequester.Default}.weight(1f).height(29.dp),scale=ButtonDefaults.scale(focusedScale=1.02f),contentPadding=PaddingValues(horizontal=5.dp),colors=ButtonDefaults.colors(containerColor=if(source.optBoolean("selected"))p.accent.copy(alpha=.18f) else p.accent.copy(alpha=.04f),contentColor=p.text,focusedContainerColor=p.accent,focusedContentColor=p.background)){Text(source.optString("label"),fontSize=9.sp,maxLines=1)}}};Spacer(Modifier.height(4.dp))}
  val browseChoices=d.optJSONArray("browse_choices")
  if(browseChoices!=null){Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(5.dp)){for(i in 0 until browseChoices.length()){val choice=browseChoices.getJSONObject(i);Button(onClick={onAction(choice.getString("action_id"))},modifier=(if(i==0)Modifier.focusRequester(browseFocus) else Modifier).focusProperties{up=firstControl;down=FocusRequester.Default}.weight(1f).height(30.dp),scale=ButtonDefaults.scale(focusedScale=1.01f),colors=ButtonDefaults.colors(containerColor=p.accent.copy(alpha=.08f),contentColor=p.text,focusedContainerColor=p.accent,focusedContentColor=p.background)){Text(choice.getString("label"),fontSize=11.sp)}}}}
  else if(d.optString("browse_action").isNotBlank()){Button(onClick={onAction(d.getString("browse_action"))},modifier=Modifier.focusRequester(browseFocus).focusProperties{up=firstControl;down=FocusRequester.Default}.fillMaxWidth().height(30.dp),scale=ButtonDefaults.scale(focusedScale=1.01f),colors=ButtonDefaults.colors(containerColor=p.accent.copy(alpha=.08f),contentColor=p.text,focusedContainerColor=p.accent,focusedContentColor=p.background)){Text(d.optString("browse_label","Browse music"),fontSize=11.sp)}}
  Spacer(Modifier.height(10.dp))
  Row(horizontalArrangement=Arrangement.spacedBy(12.dp),verticalAlignment=Alignment.CenterVertically){
   Box(Modifier.size(if(d.optBoolean("expanded"))90.dp else 54.dp).clip(RoundedCornerShape(9.dp)).background(Brush.linearGradient(listOf(Color(0xFFCF9D9C),Color(0xFF665878),Color(0xFF172540))))){
    Canvas(Modifier.fillMaxSize()){drawCircle(Color(0xFFECC7A5),size.width*.13f,Offset(size.width*.7f,size.height*.3f));val path=Path().apply{moveTo(0f,size.height*.8f);lineTo(size.width*.36f,size.height*.37f);lineTo(size.width*.65f,size.height*.75f);lineTo(size.width*.85f,size.height*.56f);lineTo(size.width,size.height*.8f);lineTo(size.width,size.height);lineTo(0f,size.height);close()};drawPath(path,Color(0xFF25364D))}
    if(item.optString("image_url").isNotBlank()) AsyncImage(model=dashboardImage(item.optString("image_url")),contentDescription=d.optString("title"),contentScale=ContentScale.Crop,modifier=Modifier.fillMaxSize())
   }
   Column(Modifier.weight(1f)){Copy(d.optString("title"),p,if(d.optBoolean("expanded"))20 else 16,true);Text(d.optString("artist"),fontSize=11.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis);Text(d.optString("source"),Modifier.padding(top=3.dp),fontSize=8.sp,letterSpacing=1.sp,color=p.accent)}
  }
  Spacer(Modifier.height(12.dp))
  Box(Modifier.fillMaxWidth().height(2.dp).background(p.muted.copy(alpha=.17f))){Box(Modifier.fillMaxWidth(timing.progress).fillMaxHeight().background(p.accent))}
  Row(Modifier.fillMaxWidth().padding(top=7.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
   Text(timing.position,fontSize=9.sp,color=p.muted,style=androidx.compose.ui.text.TextStyle(fontFeatureSettings="tnum"))

  }
 }
}

@Composable private fun CompactMusic(item:JSONObject,p:Palette,onAction:(String)->Unit,first:FocusRequester,parent:FocusRequester){
 val queue=item.optJSONObject("data")?.optJSONArray("queue")
 if(queue==null){CompactMusicPlayer(item,p,onAction,first,parent);return}
 Row(Modifier.fillMaxSize()){
  Box(Modifier.weight(1f).fillMaxHeight()){CompactMusicPlayer(item,p,onAction,first,parent)}
  Box(Modifier.padding(vertical=12.dp).width(.5.dp).fillMaxHeight().background(p.accent.copy(alpha=.12f)))
  Column(Modifier.weight(1f).fillMaxHeight().padding(10.dp)){
   Label("UP NEXT",p);Spacer(Modifier.height(7.dp))
   if(queue.length()==0)Text(item.optJSONObject("data")?.optString("queue_note") ?: "",fontSize=9.sp,lineHeight=13.sp,color=p.muted)
   for(i in 0 until minOf(queue.length(),3)){val track=queue.getJSONObject(i)
    Row(Modifier.fillMaxWidth().padding(bottom=6.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(7.dp)){
     Text("0${i+1}",fontSize=8.sp,color=p.accent)
     Column(Modifier.weight(1f)){Text(track.optString("title"),fontSize=10.sp,lineHeight=12.sp,color=p.text,maxLines=1,overflow=TextOverflow.Ellipsis);Text(track.optString("artist"),fontSize=8.sp,lineHeight=10.sp,color=p.muted,maxLines=1)}
     Text(track.optString("duration"),fontSize=8.sp,color=p.muted)
    }
   }
  }
 }
}

@Composable private fun CompactMusicPlayer(item:JSONObject,p:Palette,onAction:(String)->Unit,first:FocusRequester,parent:FocusRequester){
 val d=item.optJSONObject("data") ?: JSONObject()
 val timing=playback(d)
 Column(Modifier.fillMaxSize().padding(10.dp)){
  Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
   Box(Modifier.size(32.dp).clip(RoundedCornerShape(7.dp)).background(Brush.linearGradient(listOf(Color(0xFFCF9D9C),Color(0xFF33425D)))),contentAlignment=Alignment.Center){
    Canvas(Modifier.fillMaxSize()){drawCircle(Color(0xFFECC7A5),size.width*.13f,Offset(size.width*.7f,size.height*.3f));val path=Path().apply{moveTo(0f,size.height*.8f);lineTo(size.width*.36f,size.height*.37f);lineTo(size.width*.65f,size.height*.75f);lineTo(size.width*.85f,size.height*.56f);lineTo(size.width,size.height*.8f);lineTo(size.width,size.height);lineTo(0f,size.height);close()};drawPath(path,Color(0xFF25364D))}
    if(item.optString("image_url").isNotBlank()) AsyncImage(model=dashboardImage(item.optString("image_url")),contentDescription=d.optString("title"),contentScale=ContentScale.Crop,modifier=Modifier.fillMaxSize())
   }
   Column(Modifier.weight(1f)){Text(d.optString("title"),fontSize=12.sp,lineHeight=15.sp,fontWeight=FontWeight.Medium,color=p.text,maxLines=1,overflow=TextOverflow.Ellipsis);Text(d.optString("compact_artist",d.optString("artist")),fontSize=9.sp,lineHeight=12.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis)}
  }
  Spacer(Modifier.height(7.dp));Box(Modifier.fillMaxWidth().height(2.dp).background(p.muted.copy(alpha=.14f))){Box(Modifier.fillMaxWidth(timing.progress).fillMaxHeight().background(p.accent))}
  Spacer(Modifier.height(6.dp));Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
   Text(timing.compact,fontSize=8.sp,lineHeight=10.sp,color=p.muted,maxLines=1,style=androidx.compose.ui.text.TextStyle(fontFeatureSettings="tnum"))

  }
 }
}

@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
@Composable private fun Camera(item:JSONObject,p:Palette,detail:Boolean){
 Box(Modifier.fillMaxSize()){
  Canvas(Modifier.fillMaxSize()){
   drawRect(Brush.verticalGradient(listOf(Color(0xFF213D4C),Color(0xFF152730),Color(0xFF0B1822))))
   val house=Path().apply{moveTo(size.width*.15f,size.height*.72f);lineTo(size.width*.15f,size.height*.42f);lineTo(size.width*.47f,size.height*.15f);lineTo(size.width*.83f,size.height*.42f);lineTo(size.width*.83f,size.height*.8f);close()};drawPath(house,Color(0xFF243C46));drawRect(Color(0xFF121F29),Offset(size.width*.43f,size.height*.42f),androidx.compose.ui.geometry.Size(size.width*.14f,size.height*.4f));drawRect(p.warm.copy(alpha=.3f),Offset(size.width*.24f,size.height*.48f),androidx.compose.ui.geometry.Size(size.width*.12f,size.height*.14f));drawRect(p.warm.copy(alpha=.22f),Offset(size.width*.66f,size.height*.48f),androidx.compose.ui.geometry.Size(size.width*.1f,size.height*.14f));drawLine(Color(0xFF314B4D),Offset(0f,size.height*.84f),Offset(size.width,size.height*.74f),3.dp.toPx())
   drawRect(Brush.verticalGradient(listOf(Color.Transparent,p.background.copy(alpha=.93f))))
  }
  if(item.optString("image_url").isNotBlank()) AsyncImage(model=dashboardImage(item.optString("image_url")),contentDescription=item.optString("title"),modifier=Modifier.fillMaxSize(),contentScale=ContentScale.Crop)
  if(detail && item.optString("stream_url").isNotBlank()) Stream(item.optString("stream_url"))
  Column(Modifier.fillMaxSize().padding(if(item.optJSONObject("data")?.optBoolean("compact")==true)12.dp else 17.dp),verticalArrangement=Arrangement.SpaceBetween){
   Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label(item.optString("title").uppercase(),p);Text(item.optJSONObject("data")?.optString("badge") ?: "",fontSize=8.sp,color=p.muted)}
   Column{Copy(item.optJSONObject("data")?.optString("caption") ?: "",p,if(item.optJSONObject("data")?.optBoolean("compact")==true)12 else 16,true);if(item.optJSONObject("data")?.optBoolean("compact")!=true) Text(item.optJSONObject("data")?.optString("subtitle") ?: "",fontSize=10.sp,color=p.muted)}
  }
 }
}

@Composable private fun News(item:JSONObject,p:Palette,paused:Boolean){
 val d=item.optJSONObject("data") ?: JSONObject()
 if(d.has("briefings")){Briefings(item,p,paused);return}
 Box(Modifier.fillMaxSize()){
  Canvas(Modifier.fillMaxSize()){for(i in 0..3)drawCircle(p.accent.copy(alpha=.035f),size.height*(.5f+i*.18f),Offset(size.width*.97f,size.height*.12f),style=androidx.compose.ui.graphics.drawscope.Stroke(1.dp.toPx()))}
  Column(Modifier.fillMaxSize().padding(if(d.optBoolean("compact"))12.dp else 17.dp),verticalArrangement=Arrangement.SpaceBetween){Label(d.optString("eyebrow","THE BRIEFING"),p);Copy(d.optString("headline",item.optString("body")),p,if(d.optBoolean("compact"))13 else 19,true,Modifier.widthIn(max=270.dp));Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text(if(d.optBoolean("compact"))d.optString("compact_source","Demo feed") else d.optString("source"),fontSize=9.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis,modifier=Modifier.weight(1f));if(!d.optBoolean("compact"))Text(d.optString("count"),fontSize=9.sp,color=p.accent)}}
 }
}

@Composable private fun Briefings(item:JSONObject,p:Palette,paused:Boolean){
 val d=item.optJSONObject("data");val raw=d?.optJSONArray("briefings");val rows=(0 until (raw?.length() ?: 0)).map{raw!!.getJSONObject(it)}
 val list=rememberLazyListState();val density=LocalDensity.current;val step=with(density){22.dp.toPx()}
 val repeated=if(rows.size>5)rows+rows else rows
 val keys=rows.joinToString("|"){it.optString("key",it.optString("title"))}
 LaunchedEffect(keys,paused,d?.optBoolean("auto_scroll")){
  if(!paused && rows.size>5 && d?.optBoolean("auto_scroll")==true){
   // Keep both motion and pauses 1.5 times as fast as the original cadence.
   val cycle=(d.optInt("scroll_seconds",8).coerceAtLeast(4)*1000L/1.5).toLong()
   delay((8000L/1.5).toLong())
   while(isActive){
    if(list.firstVisibleItemIndex>=rows.size)list.scrollToItem(list.firstVisibleItemIndex-rows.size,list.firstVisibleItemScrollOffset)
    list.animateScrollBy(step,tween(1200,easing=LinearEasing))
    delay(cycle-1200)
   }
  }
 }
 Column(Modifier.fillMaxSize().padding(12.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label("NEWS BRIEFINGS",p);Text(if(d?.optString("status")=="stale")"CACHED" else "%02d".format(rows.size),fontSize=8.sp,color=p.accent)}
  Spacer(Modifier.height(6.dp))
  LazyColumn(state=list,modifier=Modifier.weight(1f)){
   itemsIndexed(repeated,key={i,row->i.toString()+":"+row.optString("key",row.optString("title"))}){_,row->
    Row(Modifier.fillMaxWidth().height(22.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(7.dp)){
     Column(Modifier.weight(1f)){
      Text(row.optString("source"),fontSize=6.sp,lineHeight=8.sp,letterSpacing=.3.sp,color=p.accent,maxLines=1)
      Text(row.optString("title"),fontSize=9.sp,lineHeight=11.sp,color=p.text,maxLines=1,overflow=TextOverflow.Ellipsis)
     }
     if(row.optString("image_url").isNotBlank())AsyncImage(model=row.optString("image_url"),contentDescription=null,contentScale=ContentScale.Crop,modifier=Modifier.size(width=35.dp,height=20.dp).clip(RoundedCornerShape(4.dp)))
    }
   }
  }
 }
}

private fun hasInnerFocus(item:JSONObject,detail:Boolean):Boolean{
 if(!detail)return false
 val type=item.optString("type");val data=item.optJSONObject("data")
 return type=="email_detail" || (type=="list" && (data?.optJSONArray("items")?.length() ?: 0)>0) || (type=="music" && ((item.optJSONArray("actions")?.length() ?: 0)>0 || data?.has("sources")==true))
}

@Composable private fun EmailDetail(item:JSONObject,p:Palette,first:FocusRequester){
 val raw=item.optJSONObject("data")?.optJSONArray("fields");val scroll=rememberScrollState();val scope=rememberCoroutineScope();val step=with(LocalDensity.current){80.dp.toPx().toInt()}
 Column(Modifier.fillMaxSize().padding(18.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label("IMPORTANT EMAIL",p);Text("UP / DOWN · SCROLL    BACK · EMAIL LIST",fontSize=8.sp,color=p.muted)}
  Spacer(Modifier.height(12.dp))
  Column(Modifier.fillMaxWidth().weight(1f).focusRequester(first).onPreviewKeyEvent{event->
   val key=event.nativeKeyEvent
   if(key.action==android.view.KeyEvent.ACTION_DOWN && key.keyCode in listOf(android.view.KeyEvent.KEYCODE_DPAD_DOWN,android.view.KeyEvent.KEYCODE_DPAD_UP)){
    val delta=if(key.keyCode==android.view.KeyEvent.KEYCODE_DPAD_DOWN)step else -step
    scope.launch{scroll.animateScrollTo((scroll.value+delta).coerceIn(0,scroll.maxValue))};true
   }else false
  }.verticalScroll(scroll).focusable()){
   for(i in 0 until (raw?.length() ?: 0)){val field=raw!!.getJSONObject(i)
    Text(field.optString("label").uppercase(),fontSize=8.sp,lineHeight=12.sp,letterSpacing=1.sp,color=p.accent)
    Text(field.optString("value"),Modifier.fillMaxWidth().padding(bottom=14.dp),fontSize=if(i==0)18.sp else 12.sp,lineHeight=if(i==0)25.sp else 18.sp,color=p.text)
   }
  }
 }
}

private fun panelsIdForAction(doc:JSONObject?,action:String):String{
 val rows=doc?.optJSONArray("panels") ?: return "weather"
 for(i in 0 until rows.length()){val row=rows.getJSONObject(i);if(row.optString("action_id")==action)return row.optString("id");val actions=row.optJSONArray("actions");for(j in 0 until (actions?.length() ?: 0)){if(actions!!.getJSONObject(j).optString("id")==action)return row.optString("id")}}
 return "weather"
}

@Composable private fun ContentList(item:JSONObject,p:Palette,onAction:(String)->Unit,first:FocusRequester){
 val d=item.optJSONObject("data") ?: JSONObject();val raw=d.optJSONArray("items");val rows=(0 until (raw?.length() ?: 0)).map{raw!!.getJSONObject(it)}
 Column(Modifier.fillMaxSize().padding(18.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label(item.optString("title").uppercase(),p);Text("D-PAD · SELECT    OK · OPEN    BACK · LEAVE",fontSize=8.sp,color=p.muted)}
  Spacer(Modifier.height(12.dp))
  if(rows.isEmpty())Text(d.optString("empty","Nothing to show"),fontSize=14.sp,color=p.muted)
  LazyColumn(contentPadding=PaddingValues(horizontal=8.dp,vertical=4.dp),verticalArrangement=Arrangement.spacedBy(d.optInt("row_spacing",6).dp)){
   itemsIndexed(rows,key={i,row->row.optString("key",row.optString("action_id")+"|"+row.optString("title")+"|"+i)}){i,row->
    Button(onClick={onAction(row.optString("action_id"))},modifier=(if(i==0)Modifier.focusRequester(first) else Modifier).fillMaxWidth().height(d.optInt("row_height",54).dp),contentPadding=PaddingValues(horizontal=10.dp,vertical=if(d.optBoolean("dense"))1.dp else 10.dp),scale=ButtonDefaults.scale(focusedScale=1f,pressedScale=1f),colors=ButtonDefaults.colors(containerColor=p.accent.copy(alpha=.03f),contentColor=p.text,focusedContainerColor=p.accent.copy(alpha=.18f),focusedContentColor=p.text)){
     Column(Modifier.weight(1f)){Text(row.optString("title"),fontSize=d.optInt("title_size",13).sp,lineHeight=if(d.optBoolean("dense"))13.sp else 17.sp,maxLines=1,overflow=TextOverflow.Ellipsis);Text(row.optString("subtitle"),fontSize=d.optInt("summary_size",9).sp,lineHeight=if(d.optBoolean("dense"))11.sp else 13.sp,color=p.muted,maxLines=1,overflow=TextOverflow.Ellipsis)}
     if(row.optString("image_url").isNotBlank())AsyncImage(model=row.optString("image_url"),contentDescription=null,contentScale=ContentScale.Crop,modifier=Modifier.size(width=65.dp,height=38.dp).clip(RoundedCornerShape(5.dp)))
    }
   }
  }
 }
}

@Composable internal fun WeatherSymbol(icon:String,p:Palette,modifier:Modifier){
 Box(modifier,contentAlignment=Alignment.Center){
  if(icon=="sun")WeatherArt(p,Modifier.fillMaxSize()) else Text(when(icon){"moon"->"☾";"rain"->"☂";"snow"->"❄";"storm"->"ϟ";else->"☁"},fontSize=28.sp,color=if(icon=="rain")p.accent else p.muted)
 }
}

@Composable private fun Facts(item:JSONObject,p:Palette){
 val items=item.optJSONObject("data")?.optJSONArray("items")
 Column(Modifier.fillMaxSize().padding(18.dp)){
  Label(item.optString("title").uppercase(),p);Spacer(Modifier.height(18.dp))
  for(row in 0 until ((items?.length() ?: 0)+1)/2){
   Row(Modifier.fillMaxWidth().weight(1f)){
    for(col in 0..1){val i=row*2+col;if(i<(items?.length() ?: 0)){val value=items!!.getJSONObject(i);Column(Modifier.weight(1f)){Text(value.optString("label"),fontSize=10.sp,color=p.muted);Text(value.optString("value"),fontSize=27.sp,fontWeight=FontWeight.Light,color=p.text)}}}
   }
  }
 }
}
@Composable private fun Chart(item:JSONObject,p:Palette){
 val d=item.optJSONObject("data") ?: JSONObject()
 if(d.has("series")){WeatherTimeline(item,p.text,p.muted);return}
 val points=d.optJSONArray("points");val n=points?.length() ?: 0
 Column(Modifier.fillMaxSize().padding(18.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Label(item.optString("title").uppercase(),p);Text(d.optString("summary"),fontSize=12.sp,color=p.accent)}
  Text(d.optString("source")+if(d.optString("status")=="stale")" · STALE" else "",fontSize=8.sp,color=p.muted)
  Canvas(Modifier.weight(1f).fillMaxWidth().padding(vertical=8.dp)){
   if(n>1){val values=(0 until n).map{points!!.getJSONObject(it).optDouble("value").toFloat()};val lo=values.minOrNull() ?: 0f;val hi=values.maxOrNull() ?: 1f;val range=(hi-lo).coerceAtLeast(1f)
    val times=(0 until n).map{runCatching{java.time.OffsetDateTime.parse(points!!.getJSONObject(it).optString("time")).toInstant().toEpochMilli().toDouble()}.getOrDefault(it.toDouble())}
    val t0=times.first();val duration=(times.last()-t0).coerceAtLeast(1.0)
    val coords=values.mapIndexed{i,v->Offset((size.width*(times[i]-t0)/duration).toFloat(),size.height*(.85f-(v-lo)/range*.7f))}
    val path=Path().apply{moveTo(coords[0].x,coords[0].y);for(i in 1 until n){val a=coords[i-1];val b=coords[i];cubicTo((a.x+b.x)/2,a.y,(a.x+b.x)/2,b.y,b.x,b.y)}}
    val fill=Path().apply{addPath(path);lineTo(size.width,size.height);lineTo(0f,size.height);close()}
    drawPath(fill,Brush.verticalGradient(listOf(p.accent.copy(alpha=.16f),Color.Transparent)))
    for(i in 0..2)drawLine(p.muted.copy(alpha=.09f),Offset(0f,size.height*i/2),Offset(size.width,size.height*i/2),.5.dp.toPx())
    drawPath(path,p.accent,style=androidx.compose.ui.graphics.drawscope.Stroke(1.8.dp.toPx()))
    coords.forEach{drawCircle(p.panel,3.6.dp.toPx(),it);drawCircle(p.accent,2.dp.toPx(),it)}
   }
  }
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){for(j in 0 until minOf(n,5)){val i=if(n<=5)j else j*(n-1)/4;Text(points!!.getJSONObject(i).optString("label"),fontSize=9.sp,color=p.muted)}}
 }
}
@Composable private fun Article(item:JSONObject,p:Palette){Row(Modifier.fillMaxSize().padding(18.dp),horizontalArrangement=Arrangement.spacedBy(20.dp)){
 Column(Modifier.weight(1f)){Label(item.optString("title").uppercase(),p);Spacer(Modifier.height(18.dp));Text(item.optString("body"),modifier=Modifier.widthIn(max=600.dp),fontSize=13.sp,lineHeight=21.sp,color=p.text.copy(alpha=.85f),maxLines=12,overflow=TextOverflow.Ellipsis)}
 if(item.optString("image_url").isNotBlank())AsyncImage(model=dashboardImage(item.optString("image_url")),contentDescription=null,contentScale=ContentScale.Crop,modifier=Modifier.width(260.dp).height(190.dp).clip(RoundedCornerShape(12.dp)))
}}

/** Installed package icons supply the real artwork without remote asset URLs. */
@Composable internal fun AppLogo(packageName:String,glyph:String,tint:String,modifier:Modifier=Modifier.size(30.dp)){
 val context=androidx.compose.ui.platform.LocalContext.current
 val bitmap=remember(context,packageName){
  if(packageName.isBlank()) null else runCatching{
   context.packageManager.getApplicationIcon(packageName).toBitmap(96,96).asImageBitmap()
  }.getOrNull()
 }
 if(bitmap!=null) Image(bitmap=bitmap,contentDescription=null,modifier=modifier.clip(RoundedCornerShape(6.dp)))
 else Text(glyph,fontSize=19.sp,fontWeight=FontWeight.Bold,color=color(tint,"#8BD7E8"))
}

private val AppDockHeight = 54.dp

@Composable private fun Dock(item:JSONObject,p:Palette,focus:Modifier,onAction:(String)->Unit,onScreensaver:(()->Unit)?=null){
 val actions=item.optJSONArray("actions")
 val icons=item.optJSONObject("data")?.optJSONArray("icons")
 val packages=(0 until (icons?.length() ?: 0)).associate{val icon=icons!!.getJSONObject(it);icon.optString("action_id") to icon.optString("package_name")}
 Row(Modifier.fillMaxWidth().height(AppDockHeight).clip(RoundedCornerShape(16.dp)).background(p.panel.copy(alpha=.6f)).border(.65.dp,p.accent.copy(alpha=.1f),RoundedCornerShape(16.dp)).horizontalScroll(rememberScrollState()).padding(horizontal=10.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
  if(onScreensaver!=null){
   DockButton("Screensaver",p,Modifier,onScreensaver){
    Canvas(Modifier.size(24.dp)){
     val w=size.width; val h=size.height
     drawRoundRect(p.accent,Offset(w*.08f,h*.2f),androidx.compose.ui.geometry.Size(w*.84f,h*.6f),androidx.compose.ui.geometry.CornerRadius(3.dp.toPx()),style=androidx.compose.ui.graphics.drawscope.Stroke(1.6.dp.toPx()))
     drawPath(Path().apply{moveTo(w*.42f,h*.34f);lineTo(w*.66f,h*.5f);lineTo(w*.42f,h*.66f);close()},p.accent)
    }
   }
  }
  for(i in 0 until (actions?.length() ?: 0)){
   val a=actions!!.getJSONObject(i)
   DockButton(a.optString("label"),p,if(i==0)focus else Modifier,{onAction(a.getString("id"))}){
    AppLogo(packages[a.optString("id")] ?: "",a.optString("glyph"),a.optString("tint"))
   }
  }
 }
}

@Composable private fun DockButton(label:String,p:Palette,modifier:Modifier,onClick:()->Unit,icon:@Composable ()->Unit){
 Button(onClick=onClick,modifier=modifier.size(44.dp,40.dp).semantics{contentDescription=label},contentPadding=PaddingValues(0.dp),shape=ButtonDefaults.shape(RoundedCornerShape(10.dp)),colors=ButtonDefaults.colors(containerColor=p.text.copy(alpha=.035f),contentColor=p.text,focusedContainerColor=p.text.copy(alpha=.14f),focusedContentColor=p.text)){
  icon()
 }
}

@Composable private fun Html(item:JSONObject){AndroidView(factory={context->WebView(context).apply{settings.javaScriptEnabled=false;settings.allowFileAccess=false;settings.allowContentAccess=false;settings.blockNetworkLoads=true;isFocusable=false;isFocusableInTouchMode=false;setBackgroundColor(0)}},update={it.loadDataWithBaseURL(null,item.optString("html"),"text/html","UTF-8",null)},onRelease={it.destroy()},modifier=Modifier.fillMaxWidth().height(220.dp))}
@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
@Composable private fun Stream(url:String) {
 val context = androidx.compose.ui.platform.LocalContext.current
 val player = remember(url) {
  ExoPlayer.Builder(context).build().apply {
   setMediaItem(MediaItem.fromUri(url))
   prepare()
   playWhenReady = true
   volume = 0f
  }
 }
 val owner = androidx.lifecycle.compose.LocalLifecycleOwner.current
 DisposableEffect(player, owner) {
  val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
   when (event) {
    androidx.lifecycle.Lifecycle.Event.ON_STOP -> player.pause()
    androidx.lifecycle.Lifecycle.Event.ON_START -> player.play()
    else -> Unit
   }
  }
  owner.lifecycle.addObserver(observer)
  onDispose {
   owner.lifecycle.removeObserver(observer)
   player.release()
  }
 }
 // Compose the video inside the clipped card, beneath its labels.
 PlayerSurface(player = player, modifier = Modifier.fillMaxSize(), surfaceType = SURFACE_TYPE_TEXTURE_VIEW)
}

@Preview(widthDp=960,heightDp=540)
@Composable fun DashboardPreview(){DashboardScreen(JSONObject(PreviewDocument),"") {}}
