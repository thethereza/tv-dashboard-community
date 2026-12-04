package dev.dashboard

import androidx.compose.runtime.Composable
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Text
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable internal fun WeatherTimeline(item:JSONObject,text:Color,muted:Color){
 val d=item.getJSONObject("data")
 val raw=d.getJSONArray("series")
 val series=(0 until raw.length()).map{raw.getJSONObject(it)}
 val values=series.flatMap{s->val a=s.getJSONArray("points");(0 until a.length()).map{a.getJSONObject(it).getDouble("value").toFloat()}}
 val isRain=d.optString("unit").startsWith("in")
 val rawLow=if(d.optBoolean("zero_baseline"))0f else values.minOrNull() ?: 0f
 val low=if(isRain)0f else kotlin.math.floor(rawLow.toDouble()).toFloat()
 val minimumStep=if(isRain) .01f else 1f
 val step=kotlin.math.ceil(((values.maxOrNull() ?: low+minimumStep*4)-low).coerceAtLeast(minimumStep*4)/(4*minimumStep)).toFloat()*minimumStep
 val high=low+4*step
 val start=d.getLong("axis_start");val end=d.getLong("axis_end");val now=d.getLong("now")
 val amber=Color(0xFFF5BC76);val cyan=Color(0xFF8BD7E8)
 val timeFormat=DateTimeFormatter.ofPattern("EEE HH:mm").withZone(ZoneId.of(d.optString("timezone","UTC")))
 fun number(v:Float)=if(isRain)String.format(java.util.Locale.US,"%.2f",v) else String.format(java.util.Locale.US,"%.0f",v)
 Column(Modifier.fillMaxSize().padding(horizontal=14.dp,vertical=8.dp)){
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
   Text(item.optString("title")+" · "+d.optString("unit"),fontSize=11.sp,color=text)
   Row(horizontalArrangement=Arrangement.spacedBy(12.dp)){
    Text("Observed ━",fontSize=8.sp,color=cyan)
    Text("Forecast ┄",fontSize=8.sp,color=amber)
    if(series.size>2)Text("Gusts ━ / ┄",fontSize=8.sp,color=Color(0xFFF4A1D0))
   }
  }
  Text(d.optString("source"),fontSize=7.sp,lineHeight=9.sp,color=muted,maxLines=1)
  Row(Modifier.weight(1f).fillMaxWidth()){
   Column(Modifier.width(30.dp).fillMaxHeight(),verticalArrangement=Arrangement.SpaceBetween){for(i in 0..4)Text(number(high-step*i),fontSize=7.sp,lineHeight=8.sp,color=muted)}
   Column(Modifier.weight(1f)){
    Canvas(Modifier.weight(1f).fillMaxWidth()){
     fun x(at:Long)=((at-start).toDouble()/(end-start)*size.width).toFloat()
     fun y(v:Float)=size.height*(.92f-(v-low)/(high-low)*.84f)
     val nowX=x(now)
     drawRect(amber.copy(alpha=.035f),Offset(nowX,0f),Size(size.width-nowX,size.height))
     for(i in 0..4){val gx=size.width*i/4;drawLine(muted.copy(alpha=.14f),Offset(gx,0f),Offset(gx,size.height),.5.dp.toPx())}
     for(i in 0..4){val gy=y(high-step*i);drawLine(muted.copy(alpha=.22f),Offset(0f,gy),Offset(size.width,gy),.65.dp.toPx())}
     drawLine(text.copy(alpha=.6f),Offset(nowX,0f),Offset(nowX,size.height),1.dp.toPx(),pathEffect=PathEffect.dashPathEffect(floatArrayOf(3.dp.toPx(),3.dp.toPx())))
     for(s in series){
      val a=s.getJSONArray("points");val tint=Color(android.graphics.Color.parseColor(s.getString("color")))
      val path=Path()
      for(i in 0 until a.length()){
       val point=a.getJSONObject(i);val px=x(point.getLong("x"));val py=y(point.getDouble("value").toFloat())
       if(i==0)path.moveTo(px,py) else path.lineTo(px,py)
       if(a.length()==1)drawCircle(tint,2.dp.toPx(),Offset(px,py))
      }
      drawPath(path,tint,style=Stroke(1.5.dp.toPx(),pathEffect=if(s.optBoolean("dashed"))PathEffect.dashPathEffect(floatArrayOf(5.dp.toPx(),3.dp.toPx())) else null))
     }
    }
   }
  }
  Row(Modifier.fillMaxWidth().padding(start=30.dp),horizontalArrangement=Arrangement.SpaceBetween){for(i in 0..4)Text(if(i==2)"NOW" else timeFormat.format(Instant.ofEpochMilli(start+(end-start)*i/4)),fontSize=7.sp,color=if(i==2)text else muted)}
  if(values.isEmpty())Text("Data unavailable",fontSize=8.sp,color=muted)
 }
}
