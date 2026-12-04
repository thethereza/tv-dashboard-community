package dev.dashboard

import android.app.*
import android.content.*
import android.graphics.PixelFormat
import android.os.*
import android.provider.Settings
import android.view.*
import android.widget.*
import okhttp3.*
import org.json.JSONObject
import androidx.compose.ui.platform.ComposeView
import androidx.compose.runtime.mutableStateOf
import androidx.lifecycle.*
import androidx.savedstate.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.UUID

/** Focusable overlay keeps the HDMI input active underneath. Back releases focus. */
class OverlayService: Service(), LifecycleOwner, SavedStateRegistryOwner {
 private val registry=LifecycleRegistry(this)
 override val lifecycle:Lifecycle get()=registry
 private val stateController=SavedStateRegistryController.create(this)
 override val savedStateRegistry:SavedStateRegistry get()=stateController.savedStateRegistry
 private val document=mutableStateOf<JSONObject?>(null)
 private val message=mutableStateOf("Your home, at a glance")
 override fun onCreate(){super.onCreate();stateController.performAttach();stateController.performRestore(null);registry.currentState=Lifecycle.State.RESUMED;androidx.core.content.ContextCompat.registerReceiver(this,screenOff,IntentFilter(Intent.ACTION_SCREEN_OFF).apply{addAction(Intent.ACTION_CLOSE_SYSTEM_DIALOGS)},androidx.core.content.ContextCompat.RECEIVER_EXPORTED)}
 private val musicNavigation=MusicNavigation()
 private var musicRequestKey=""
 private var musicRequestId=""
 private val client=OkHttpClient.Builder().readTimeout(60,java.util.concurrent.TimeUnit.SECONDS).pingInterval(25,java.util.concurrent.TimeUnit.SECONDS).build()
 private val handler=Handler(Looper.getMainLooper())
 private var socket:WebSocket?=null
 private var overlay:android.view.View?=null
 private var stopping=false
 private var busy=false
 private var widgetEpoch=0
 private val widgets=WidgetUpdates({endpoint},{token},{document.value},{privacy.revealed},{"$widgetEpoch:${privacy.generation}"},{overlay!=null && !busy}){document.value=it}
 private val privacy=EmailPrivacy()
 private val screenOff=object:BroadcastReceiver(){override fun onReceive(context:Context,intent:Intent){if(intent.action==Intent.ACTION_SCREEN_OFF || intent.getStringExtra("reason") in listOf("homekey","recentapps"))dismiss()}}
 private lateinit var endpoint:String
 private lateinit var token:String
 override fun onBind(intent:Intent?)=null
 override fun onStartCommand(intent:Intent?,flags:Int,startId:Int):Int {
  dismiss()
  if(intent?.action=="dev.dashboard.HIDE_OVERLAY")return START_NOT_STICKY
  val prefs=getSharedPreferences("connection",0)
  endpoint=intent?.getStringExtra("backend") ?: prefs.getString("backend","")!!
  token=intent?.getStringExtra("token") ?: prefs.getString("token","")!!
  prefs.edit().putString("backend",endpoint).putString("token",token).apply()
  val nm=getSystemService(NotificationManager::class.java)
  nm.createNotificationChannel(NotificationChannel("dashboard","Dashboard connection",NotificationManager.IMPORTANCE_LOW))
  startForeground(1,Notification.Builder(this,"dashboard").setContentTitle("TV dashboard ready").setSmallIcon(android.R.drawable.ic_menu_view).build())
  socket?.close(1000,"Reconnect"); connect()
  return START_NOT_STICKY
 }
 private fun connect() {
  if(stopping || endpoint.isBlank()) return
  socket=client.newWebSocket(Request.Builder().url(endpoint.replaceFirst("http","ws")+"/events").header("Authorization","Bearer $token").build(),object:WebSocketListener(){
   override fun onMessage(ws:WebSocket,text:String){
    runCatching {
     val event=JSONObject(text)
     if(event.optString("type")=="refresh")return
     val next=event.getJSONObject("screen")
     handler.post {when(event.optString("type")){"activate"->show(next);"update"->if(overlay!=null){if(privacy.revealed)refreshScreen() else document.value=privacy.filter(next)}}}
    }
   }
   override fun onFailure(ws:WebSocket,t:Throwable,response:Response?){if(ws==socket){if(!stopping)handler.postDelayed({connect()},5000)}}
   override fun onClosing(ws:WebSocket,code:Int,reason:String){ws.close(code,reason)}
   override fun onClosed(ws:WebSocket,code:Int,reason:String){if(ws==socket){if(!stopping)handler.postDelayed({connect()},5000)}}
  })
 }
 private fun refreshScreen(){
  if(overlay==null || busy)return
  val generation=privacy.generation
  val id=document.value?.optString("id") ?: "home"
  client.newCall(Request.Builder().url(endpoint+"/screen?screen_id="+android.net.Uri.encode(id)).header("Authorization","Bearer $token").header("X-Dashboard-Private",if(privacy.revealed)"email" else "").build()).enqueue(object:Callback{
   override fun onFailure(call:Call,e:java.io.IOException){}
   override fun onResponse(call:Call,response:Response){response.use{val next=runCatching{JSONObject(it.body?.string() ?: "")}.getOrNull();if(it.isSuccessful && next!=null)handler.post{if(generation==privacy.generation && !busy && overlay!=null && (document.value?.optString("id") ?: "home")==id)document.value=privacy.filter(next)}}}
  })
 }
 private fun hideEmail(){privacy.reset();busy=false;document.value=privacy.filter(document.value)}
 private fun dismiss(){widgetEpoch++;widgets.stop();hideEmail();overlay?.let {getSystemService(WindowManager::class.java).removeView(it)};overlay=null}
 private fun show(doc:JSONObject){
  if(!Settings.canDrawOverlays(this)) return
  dismiss()
  document.value=privacy.filter(doc)
  val view=ComposeView(this).apply {
   setViewTreeLifecycleOwner(this@OverlayService)
   setViewTreeSavedStateRegistryOwner(this@OverlayService)
   setContent {DashboardScreen(document.value,message.value,onValueAction={id,value->action(id,value)}){action(it)}}
  }
  val frame=object:FrameLayout(this){
   override fun onWindowFocusChanged(hasWindowFocus:Boolean){super.onWindowFocusChanged(hasWindowFocus);if(!hasWindowFocus){hideEmail()}else refreshScreen()}
   override fun dispatchKeyEvent(event:KeyEvent):Boolean {
    if(privacy.key(event,document.value?.optString("id")=="home")){busy=false;refreshScreen()}
    if(event.keyCode==KeyEvent.KEYCODE_BACK && androidx.core.view.ViewCompat.getRootWindowInsets(this)?.isVisible(androidx.core.view.WindowInsetsCompat.Type.ime())==true)return super.dispatchKeyEvent(event)
    if(event.keyCode==KeyEvent.KEYCODE_BACK){if(event.action==KeyEvent.ACTION_UP){if(document.value?.optBoolean("detail")==true) action("back") else dismiss()};return true}
    if(event.keyCode==KeyEvent.KEYCODE_MENU){if(event.action==KeyEvent.ACTION_UP){startActivity(Intent(this@OverlayService,ConnectionActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));dismiss()};return true}
    return super.dispatchKeyEvent(event)
   }
  }
  frame.setViewTreeLifecycleOwner(this)
  frame.setViewTreeSavedStateRegistryOwner(this)
  frame.addView(view)
  overlay=frame
  getSystemService(WindowManager::class.java).addView(frame,WindowManager.LayoutParams(-1,-1,WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,PixelFormat.TRANSLUCENT))
  widgets.start()
 }
 private fun action(requested:String,value:Any?=null){
  if(requested.startsWith("launch:")){
   val error=launchDashboardApp(document.value,requested)
   if(error==null)dismiss() else message.value=error
   return
  }
  if(busy) return
  val previous=document.value?.optString("id") ?: "home"
  val destination=musicNavigation.destination(requested,previous,value)
  val id=destination.first!!
  val actionValue=destination.second
  val musicKey=(id ?: "")+":"+(actionValue?.toString() ?: "")+":"+previous
  val isMusic=(id ?: "").startsWith("library:play-") || (id ?: "").startsWith("library:add-")
  if(isMusic && musicRequestKey!=musicKey){musicRequestKey=musicKey;musicRequestId=UUID.randomUUID().toString()}
  val requestId=if(isMusic)musicRequestId else UUID.randomUUID().toString()
  if(busy) return
  val generation=privacy.generation
  widgetEpoch++
  busy=true
  val body=JSONObject().put("action_id",id).put("value",actionValue).put("request_id",requestId).put("screen_id",document.value?.optString("id") ?: "home").toString().toRequestBody("application/json".toMediaType())
  client.newCall(Request.Builder().url(endpoint+"/actions").header("Authorization","Bearer $token").header("X-Dashboard-Private",if(privacy.revealed)"email" else "").post(body).build()).enqueue(object:Callback{
   override fun onFailure(call:Call,e:java.io.IOException){handler.post{if(generation!=privacy.generation || overlay==null)return@post;busy=false;message.value="Offline · try again"}}
   override fun onResponse(call:Call,response:Response){response.use{val result=runCatching{JSONObject(it.body?.string() ?: "")}.getOrNull();val ok=it.isSuccessful;handler.post{if(generation!=privacy.generation || overlay==null)return@post;busy=false;if(ok && result!=null){musicRequestKey="";if(result.optBoolean("dismiss")) dismiss() else {musicNavigation.accept(previous,result.optString("id"),id);document.value=privacy.filter(result)};message.value="Your home, at a glance";if(result.optString("open_url").isNotBlank()){if(openDashboardUrl(result.getString("open_url")))dismiss() else message.value="Browser could not be opened"}}else message.value=result?.optString("detail","Action failed") ?: "Action failed"}}}
  })
 }

 override fun onDestroy(){widgets.stop();unregisterReceiver(screenOff);stopping=true;registry.currentState=Lifecycle.State.DESTROYED;handler.removeCallbacksAndMessages(null);socket?.cancel();dismiss();client.dispatcher.executorService.shutdown();super.onDestroy()}
}
