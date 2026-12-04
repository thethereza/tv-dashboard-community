package dev.dashboard
import android.app.Activity
import android.os.Bundle
import android.content.Intent
import android.widget.*
import android.text.InputType

class ConnectionActivity:Activity(){
 override fun onCreate(state:Bundle?){
  super.onCreate(state)
  val prefs=getSharedPreferences("connection",0)
  val column=LinearLayout(this).apply{orientation=LinearLayout.VERTICAL;setPadding(64,40,64,40);setBackgroundColor(0xFF081323.toInt())}
  column.addView(TextView(this).apply{text="Connect your dashboard";textSize=30f;setTextColor(-1)})
  val endpoint=EditText(this).apply{hint="Backend URL, e.g. http://dashboard.example:8766";setText(prefs.getString("backend",""));setTextColor(-1);setHintTextColor(0xFFAAAAAA.toInt());inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI;isSingleLine=true}
  val token=EditText(this).apply{hint="Backend token";setText(prefs.getString("token",""));setTextColor(-1);setHintTextColor(0xFFAAAAAA.toInt());inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD;isSingleLine=true}
  column.addView(endpoint);column.addView(token)
  val error=TextView(this).apply{setTextColor(0xFFFFAAAA.toInt())}
  column.addView(Button(this).apply{text="Connect";setOnClickListener{
   val url=endpoint.text.toString().trim().trimEnd('/')
   val secret=token.text.toString().trim()
   val parsed=runCatching{java.net.URI(url)}.getOrNull()
   if(parsed?.scheme !in listOf("http","https") || parsed?.host.isNullOrBlank() || secret.isBlank()){error.text="Enter an HTTP(S) address and a token";return@setOnClickListener}
   prefs.edit().putString("backend",url).putString("token",secret).apply()
   startActivity(Intent(this@ConnectionActivity,DashboardActivity::class.java));finish()
  }})
  column.addView(error)
  setContentView(column);endpoint.requestFocus()
 }
}
