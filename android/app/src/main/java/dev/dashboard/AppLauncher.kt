package dev.dashboard

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import org.json.JSONObject

/** Null means success; otherwise a message suitable for display beside the shortcut. */
fun Context.launchDashboardApp(document:JSONObject?, action:String):String? {
 val panels=document?.optJSONArray("panels")
 var packageName=""
 var label="App"
 for(i in 0 until (panels?.length() ?: 0)) {
  val panel=panels!!.optJSONObject(i) ?: continue
  val icons=panel.optJSONObject("data")?.optJSONArray("icons")
  for(j in 0 until (icons?.length() ?: 0)) {
   val icon=icons!!.optJSONObject(j) ?: continue
   if(icon.optString("action_id")==action)packageName=icon.optString("package_name")
  }
  val actions=panel.optJSONArray("actions")
  for(j in 0 until (actions?.length() ?: 0)) {
   val item=actions!!.optJSONObject(j) ?: continue
   if(item.optString("id")==action)label=item.optString("label","App")
  }
 }
 if(packageName.isBlank())return "$label shortcut is unavailable"
 return try {
  val intent=packageManager.getLeanbackLaunchIntentForPackage(packageName)
   ?: packageManager.getLaunchIntentForPackage(packageName)
   ?: return "$label is not installed or has no launch activity"
  startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
  null
 } catch(e:ActivityNotFoundException) {
  "$label could not be opened"
 } catch(e:SecurityException) {
  "$label could not be opened: permission denied"
 }
}
