package dev.dashboard

import android.content.Context
import android.content.Intent
import android.net.Uri

/** Open content in the user's browser, keeping external scripts outside the dashboard. */
fun Context.openDashboardUrl(value:String):Boolean {
 val uri=Uri.parse(value)
 if(uri.scheme !in listOf("http","https") || uri.host.isNullOrBlank())return false
 return try{startActivity(Intent(Intent.ACTION_VIEW,uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));true}catch(e:android.content.ActivityNotFoundException){false}catch(e:SecurityException){false}
}
