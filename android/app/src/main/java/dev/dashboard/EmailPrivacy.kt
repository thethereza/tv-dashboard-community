package dev.dashboard

import android.view.KeyEvent
import org.json.JSONObject

/** Local session reveal. Backend bearer authentication still protects the feed. */
internal class EmailPrivacy {
 var revealed=false
  private set
 var generation=0
  private set
 fun reset(){revealed=false;generation++}
 fun key(event:KeyEvent,overview:Boolean):Boolean {
  if(!overview || event.keyCode!=KeyEvent.KEYCODE_INFO || event.action!=KeyEvent.ACTION_DOWN || event.repeatCount!=0)return false
  revealed=!revealed
  generation++
  return true
 }
 fun filter(doc:JSONObject?):JSONObject? {
  if(doc==null || revealed)return doc
  if(doc.optString("id")=="email" || doc.optString("id").startsWith("email:"))return null
  val copy=JSONObject(doc.toString())
  val panels=copy.optJSONArray("panels") ?: return copy
  for(i in panels.length()-1 downTo 0){val p=panels.getJSONObject(i);if(p.optString("type") in listOf("email","email_detail") || p.optString("action_id").startsWith("email"))panels.remove(i)}
  return copy
 }
}
