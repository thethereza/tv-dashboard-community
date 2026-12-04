package dev.dashboard

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.text.InputType
import android.view.KeyEvent
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText

/** The same native IME path used by OpenClaw chat supports Fire TV dictation.
 * Alexa owns microphone capture; the focused editor receives the resulting text.
 */
internal class RemoteTextEditor(context: Context) : EditText(context) {
    var onFinish: (() -> Unit)? = null
    private var openRequested = false
    override fun onKeyPreIme(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK && event.action == KeyEvent.ACTION_UP) {
            onFinish?.invoke(); return true
        }
        return super.onKeyPreIme(keyCode, event)
    }
    fun openKeyboard() {
        openRequested = true
        requestFocus()
        post {
            if (hasWindowFocus() && isAttachedToWindow) {
                (context.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager).showSoftInput(this, 0)
                openRequested = false
            }
        }
    }
    override fun onWindowFocusChanged(hasWindowFocus: Boolean) {
        super.onWindowFocusChanged(hasWindowFocus)
        if (hasWindowFocus && openRequested) openKeyboard()
    }
    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_DPAD_CENTER || keyCode == KeyEvent.KEYCODE_ENTER) {
            openKeyboard(); return true
        }
        return super.onKeyUp(keyCode, event)
    }
    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_DPAD_CENTER || keyCode == KeyEvent.KEYCODE_ENTER) return true
        return super.onKeyDown(keyCode, event)
    }
    init { setOnClickListener { openKeyboard() } }
}

internal fun showRemoteTextEntry(context: Context, title: String, initial: String, search: Boolean = false, onDone: (String) -> Unit): AlertDialog {
    val editor = RemoteTextEditor(context).apply {
        hint = if (search) "Artist, album or song" else title
        setSingleLine(true)
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
        imeOptions = if (search) EditorInfo.IME_ACTION_SEARCH else EditorInfo.IME_ACTION_DONE
        filters = arrayOf(android.text.InputFilter.LengthFilter(if (search) 256 else 8192))
        setText(initial)
    }
    val dialog = AlertDialog.Builder(context).setTitle(title).setView(editor).setPositiveButton(if (search) "Search" else "Done") { _, _ -> }.create()
    editor.onFinish = { dialog.dismiss() }
    editor.setOnEditorActionListener { _, action, _ ->
        if (action == EditorInfo.IME_ACTION_DONE || action == EditorInfo.IME_ACTION_SEARCH) { dialog.dismiss(); true } else false
    }
    dialog.setOnDismissListener { onDone(editor.text.toString().trim()) }
    if (context !is Activity) dialog.window?.setType(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY)
    dialog.show()
    editor.openKeyboard()
    return dialog
}

/** Client-local history restores the backend's authored page, including search. */
internal class MusicNavigation {
    private val parents = java.util.ArrayDeque<String>()
    fun destination(action: String?, current: String, value: Any?): Pair<String?, Any?> {
        if (action == "back" && current.startsWith("library:") && parents.isNotEmpty()) return "library:return" to parents.peekLast()
        return action to value
    }
    fun accept(previous: String, next: String, action: String?) {
        if (action == "library:return" && parents.isNotEmpty()) parents.removeLast()
        if (!next.startsWith("library:")) { parents.clear(); return }
        if (previous.startsWith("library:") && previous != next && action != null && action !in listOf("back", "library:return")) parents.addLast(previous)
        while (parents.size > 32) parents.removeFirst()
    }
}
