package dev.dashboard

import android.widget.EditText
import android.view.inputmethod.InputMethodManager
import android.content.Context
import androidx.compose.runtime.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.foundation.background
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.foundation.focusable
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.tv.material3.*
import kotlinx.coroutines.delay
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.UUID

@Composable internal fun ChatPanel(entry:androidx.compose.ui.focus.FocusRequester,weather:androidx.compose.ui.focus.FocusRequester){
 val context=androidx.compose.ui.platform.LocalContext.current
 val prefs=context.getSharedPreferences("connection",0)
 val endpoint=prefs.getString("backend","")!!
 val token=prefs.getString("token","")!!
 val client=remember{OkHttpClient.Builder().callTimeout(35,java.util.concurrent.TimeUnit.SECONDS).build()}
 var transcript by remember{mutableStateOf("Connecting…")}
 var draft by androidx.compose.runtime.saveable.rememberSaveable{mutableStateOf("")}
 var working by remember{mutableStateOf(false)}
 var pending by remember{mutableStateOf(false)}
 var error by remember{mutableStateOf("")}
 var requestId by androidx.compose.runtime.saveable.rememberSaveable{mutableStateOf(UUID.randomUUID().toString())}
 val scroll=rememberScrollState()
 val composer=entry
 val clear=remember{androidx.compose.ui.focus.FocusRequester()}
 var inputDialog by remember{mutableStateOf<android.app.AlertDialog?>(null)}
 var restoreFocus by remember{mutableStateOf(0)}
 fun restoreComposer(){restoreFocus++}
 LaunchedEffect(restoreFocus){if(restoreFocus>0){withFrameNanos{};withFrameNanos{};composer.requestFocus()}}
 fun editMessage(){
  inputDialog=showRemoteTextEntry(context,"Enter message",draft){text->
   if(text!=draft)requestId=UUID.randomUUID().toString()
   draft=text
   inputDialog=null
   restoreComposer()
  }
 }
 fun request(path:String,body:String?=null,done:(Boolean,String)->Unit){
  val builder=Request.Builder().url(endpoint+path).header("Authorization","Bearer $token")
  if(body!=null)builder.post(body.toRequestBody("application/json".toMediaType()))
  client.newCall(builder.build()).enqueue(object:Callback{
   override fun onFailure(call:Call,e:java.io.IOException){android.os.Handler(android.os.Looper.getMainLooper()).post{done(false,"")}}
   override fun onResponse(call:Call,response:Response){response.use{val text=it.body?.string() ?: "";val ok=it.isSuccessful;android.os.Handler(android.os.Looper.getMainLooper()).post{done(ok,text)}}}
  })
 }
 LaunchedEffect(endpoint){while(true){request("/chat"){ok,text->if(ok){val doc=JSONObject(text);val rows=doc.getJSONArray("messages");transcript=(0 until rows.length()).joinToString("\n\n"){val row=rows.getJSONObject(it);(if(row.getString("role")=="user")"You" else "OpenClaw")+"\n"+row.getString("text")}.ifBlank{"Ask OpenClaw a question"};working=doc.optBoolean("working");error=""}else error="OpenClaw unavailable"};delay(4000)}}
 DisposableEffect(Unit){onDispose{inputDialog?.setOnDismissListener(null);inputDialog?.dismiss();client.dispatcher.cancelAll()}}
 Column(Modifier.fillMaxSize().padding(12.dp)){
  Text("OpenClaw",fontSize=16.sp,color=androidx.compose.ui.graphics.Color.White)
  Text(transcript,modifier=Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll),fontSize=11.sp,lineHeight=15.sp,color=androidx.compose.ui.graphics.Color.White)
  Text(if(working)"Working…" else error,fontSize=11.sp,color=androidx.compose.ui.graphics.Color.LightGray)
  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)){
   Button(colors=ButtonDefaults.colors(containerColor=androidx.compose.ui.graphics.Color(0xFF18304C),contentColor=androidx.compose.ui.graphics.Color.White,focusedContainerColor=androidx.compose.ui.graphics.Color(0xFF8BD7E8),focusedContentColor=androidx.compose.ui.graphics.Color(0xFF081323)),modifier=Modifier.weight(1f).focusRequester(composer).focusProperties{left=weather;right=if(draft.isNotBlank())clear else androidx.compose.ui.focus.FocusRequester.Default},enabled=!pending,onClick={
    if(draft.isBlank())editMessage()
    else if(!working){
     pending=true
     request("/chat/send",JSONObject().put("message",draft).put("request_id",requestId).toString()){ok,_->
      pending=false
      if(ok){draft="";requestId=UUID.randomUUID().toString();working=true;error=""}
      else error="Send uncertain; retry unchanged to avoid duplication"
     }
    }
   }){Text(if(pending)"Sending…" else if(draft.isBlank())"Enter message" else draft,maxLines=3,fontSize=14.sp)}
   if(draft.isNotBlank())Button(modifier=Modifier.focusRequester(clear).focusProperties{left=composer},onClick={draft="";requestId=UUID.randomUUID().toString();error="";restoreComposer()},contentPadding=PaddingValues(horizontal=10.dp)){Text("Clear",fontSize=12.sp)}
  }
  if(working)Button(onClick={request("/chat/stop","{}"){ok,_->if(!ok)error="Could not stop request"}}){Text("Stop")}
 }
}
