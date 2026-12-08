package dev.dashboard

import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import okhttp3.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Poll cached widget groups independently; never replace a window or navigate. */
internal class WidgetUpdates(
 private val endpoint:()->String, private val token:()->String,
 private val document:()->JSONObject?, private val privateEmail:()->Boolean,
 private val version:()->String, private val allowed:()->Boolean,
 private val apply:(JSONObject)->Unit
){
 private val http=OkHttpClient.Builder().callTimeout(6,TimeUnit.SECONDS).build()
 private val handler=Handler(Looper.getMainLooper())
 private val next=mutableMapOf<String,Long>()
 private var running=false
 private var epoch=0
 private var inFlight=false
 private var screen=""
 private var failures=0
 private var retryAt=0L
 private val tick=object:Runnable{override fun run(){if(!running)return;poll();handler.postDelayed(this,250)}}
 fun start(){if(running)return;running=true;epoch++;next.clear();failures=0;retryAt=0;handler.post(tick)}
 fun stop(){running=false;epoch++;inFlight=false;handler.removeCallbacksAndMessages(null);http.dispatcher.cancelAll()}
 private fun intervals(id:String):Map<String,Long>{
  val groups=when{
   id=="home"->linkedMapOf("music" to 1000L,"environment" to 5000L,"weather" to 600000L,"calendar" to 300000L,"news" to 900000L)
   id=="music"->linkedMapOf("music" to 1000L)
   id.startsWith("library:")->linkedMapOf("music" to 5000L,"library" to 60000L)
   id=="weather"->linkedMapOf("weather" to 300000L)
   id=="agenda" || id.startsWith("event:")->linkedMapOf("calendar" to 300000L)
   id=="news" || id.startsWith("news:")->linkedMapOf("news" to 900000L)
   else->linkedMapOf<String,Long>()
  }
  if(privateEmail() && (id=="home" || id=="email" || id.startsWith("email:")))groups["emails"]=5000L
  groups["clock"]=30000L
  return groups
 }
 private fun poll(){
  if(inFlight || !allowed())return
  val current=document() ?: return
  val id=current.optString("id");val stamp=version()+":"+id
  if(screen!=stamp){screen=stamp;next.clear()}
  val now=SystemClock.elapsedRealtime()
  if(now<retryAt)return
  val periods=intervals(id).toMutableMap()
  val panels=current.optJSONArray("panels")
  if(id=="home" && panels!=null && (0 until panels.length()).any {
   panels.optJSONObject(it)?.optString("type")=="sensor_trends"
  }){
   periods["sensor_readings"]=5000L
   periods["sensor_history"]=300000L
  }
  val due=periods.keys.filter{now>=(next[it] ?: 0L)}
  if(due.isEmpty())return
  due.forEach{next[it]=now+periods.getValue(it)}
  val requestEpoch=epoch
  inFlight=true
  val req=Request.Builder().url(endpoint()+"/widgets?screen_id="+android.net.Uri.encode(id)+"&groups="+due.joinToString(",")).header("Authorization","Bearer "+token()).header("X-Dashboard-Private",if(privateEmail())"email" else "").build()
  fun complete(patch:JSONObject?){handler.post{
   if(!running || epoch!=requestEpoch)return@post
   inFlight=false
   if(patch==null){failures++;retryAt=SystemClock.elapsedRealtime()+minOf(30000L,1000L shl minOf(failures,5));return@post}
   failures=0;retryAt=0
   if(!allowed() || version()+":"+(document()?.optString("id") ?: "")!=stamp || patch.optString("screen_id")!=id)return@post
   val retry=patch.optJSONArray("retry") ?: JSONArray()
   for(i in 0 until retry.length())next[retry.getString(i)]=SystemClock.elapsedRealtime()+1000
   val old=document() ?: return@post
   val merged=mergeWidgetPatch(old,patch)
   if(merged!==old)apply(merged)
  }}
  http.newCall(req).enqueue(object:Callback{
   override fun onFailure(call:Call,e:IOException){complete(null)}
   override fun onResponse(call:Call,response:Response){response.use{complete(if(it.isSuccessful)runCatching{JSONObject(it.body?.string() ?: "")}.getOrNull() else null)}}
  })
 }
}

/** Retain every unchanged panel object so Compose/artwork/focus state survives. */
internal fun mergeWidgetPatch(old:JSONObject,patch:JSONObject):JSONObject{
 if(old.optString("id")!=patch.optString("screen_id"))return old
 val replacements=mutableMapOf<String,JSONObject>()
 val panels=patch.optJSONArray("panels") ?: JSONArray()
 for(i in 0 until panels.length()){val panel=panels.getJSONObject(i);replacements[panel.getString("id")]=panel}
 val dataUpdates=patch.optJSONObject("data_updates") ?: JSONObject()
 val original=old.optJSONArray("panels") ?: return old
 val result=JSONArray();var changed=false
 for(i in 0 until original.length()){
  val panel=original.getJSONObject(i);val id=panel.getString("id")
  var updated=replacements[id] ?: panel
  val delta=dataUpdates.optJSONObject(id)
  if(delta!=null){
   updated=JSONObject(updated.toString())
   val data=updated.optJSONObject("data") ?: JSONObject()
   delta.keys().forEach{key->data.put(key,delta.get(key))}
   updated.put("data",data)
  }
  if(updated.toString()==panel.toString())updated=panel else changed=true
  result.put(updated)
 }
 val header=patch.optJSONObject("header") ?: JSONObject()
 header.keys().forEach{key->if(old.opt(key)!=header.opt(key))changed=true}
 if(!changed)return old
 val merged=JSONObject()
 old.keys().forEach{key->merged.put(key,old.get(key))}
 merged.put("panels",result)
 header.keys().forEach{key->merged.put(key,header.get(key))}
 return merged
}
