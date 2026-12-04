package dev.dashboard.receiver;

import android.app.Service;
import android.content.*;
import android.graphics.Color;
import android.media.AudioManager;
import android.os.*;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.*;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Displays an expiring overlay and restores audio it acquired. */
public final class FullscreenLayer {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final String NEWS_STACK_PREFIX = "news-stack-v1:";
    private static State state;

    static void present(Service owner, OverlayCommand command) {
        MAIN.post(() -> {
            if (command.clear()) {
                if (state != null && state.owner == owner) state.close();
                else releaseAudio(owner);
                return;
            }
            if (!Settings.canDrawOverlays(owner) ||
                    !owner.getSystemService(PowerManager.class).isInteractive()) return;
            try {
                if (state == null || state.owner != owner) {
                    if (state != null) state.close();
                    state = new State(owner, command.panel());
                }
                state.update(command.title(), command.message(), command.seconds(), command.panel());
            } catch (RuntimeException error) {
                android.util.Log.e("DashboardOverlay", "Display failed", error);
                if (state != null) state.close();
            }
        });
    }
    private static void acquireAudio(Service owner) {
        SharedPreferences prefs = owner.getSharedPreferences("fullscreen_audio",0);
        AudioManager audio = (AudioManager)owner.getSystemService(Context.AUDIO_SERVICE);
        if (prefs.getBoolean("owned",false) || audio.isStreamMute(AudioManager.STREAM_MUSIC)) return;
        prefs.edit().putBoolean("owned",true).putBoolean("pending",true).commit();
        audio.adjustStreamVolume(AudioManager.STREAM_MUSIC,AudioManager.ADJUST_MUTE,0);
        prefs.edit().putInt("volume",audio.getStreamVolume(AudioManager.STREAM_MUSIC)).putBoolean("pending",false).commit();
    }
    private static void releaseAudio(Service owner) {
        SharedPreferences prefs = owner.getSharedPreferences("fullscreen_audio",0);
        if (!prefs.getBoolean("owned",false)) return;
        try {
            AudioManager audio = (AudioManager)owner.getSystemService(Context.AUDIO_SERVICE);
            if (AudioOwnership.shouldRestore(true, prefs.getBoolean("pending", false),
                    audio.isStreamMute(AudioManager.STREAM_MUSIC),
                    prefs.getInt("volume", -1), audio.getStreamVolume(AudioManager.STREAM_MUSIC))) {
                audio.adjustStreamVolume(AudioManager.STREAM_MUSIC,AudioManager.ADJUST_UNMUTE,0);
            }
            prefs.edit().clear().commit();
        } catch (RuntimeException error) {
            android.util.Log.e("DashboardOverlay","Audio restoration failed",error);
        }
    }
    public static void recover(final Service owner) {
        MAIN.post(new Runnable() { public void run() { releaseAudio(owner); }});
    }
    public static void shutdown(final Service owner) {
        MAIN.post(new Runnable() { public void run() {
            if (state != null && state.owner == owner) state.close();
        }});
    }

    private static final class NewsStack {
        final String breakId;
        final long sequence;
        final JSONArray stories;

        NewsStack(String message) throws JSONException {
            JSONObject data = new JSONObject(message.substring(NEWS_STACK_PREFIX.length()));
            breakId = data.getString("break");
            sequence = data.getLong("sequence");
            stories = data.getJSONArray("stories");
            if (breakId.isEmpty() || sequence < 0 || stories.length() == 0 || stories.length() > 6) {
                throw new JSONException("Invalid ad news stack");
            }
            for (int i = 0; i < stories.length(); i++) {
                JSONObject row = stories.getJSONObject(i);
                row.getString("title");
                row.getString("summary");
            }
        }
    }

    private static final class StoryViewport extends FrameLayout {
        StoryViewport(Context context) { super(context); }

        @Override protected void onMeasure(int widthSpec, int heightSpec) {
            super.onMeasure(widthSpec, heightSpec);
            getChildAt(0).measure(MeasureSpec.makeMeasureSpec(getMeasuredWidth(), MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
        }
    }

    private static final class State {
        final Service owner;
        boolean rightPanel;
        final WindowManager manager;
        final LinearLayout panel;
        final TextView heading, body, clock;
        final StoryViewport viewport;
        final LinearLayout storyViews;
        NewsStack current;
        boolean attached;
        boolean registered;
        final Runnable expiry = new Runnable() { public void run() { close(); }};
        final BroadcastReceiver screenOff = new BroadcastReceiver() {
            public void onReceive(Context context, Intent intent) {
                if (Intent.ACTION_SCREEN_OFF.equals(intent.getAction())) { close(); return; }
                SharedPreferences prefs = owner.getSharedPreferences("fullscreen_audio",0);
                AudioManager audio = (AudioManager)owner.getSystemService(Context.AUDIO_SERVICE);
                if (prefs.getBoolean("owned",false) && !prefs.getBoolean("pending",false) &&
                    (!audio.isStreamMute(AudioManager.STREAM_MUSIC) || audio.getStreamVolume(AudioManager.STREAM_MUSIC)!=prefs.getInt("volume",-1))) {
                    prefs.edit().clear().commit();
                }
            }
        };
        int dp(int n) { return Math.round(n * owner.getResources().getDisplayMetrics().density); }
        TextView text(int size, int color) {
            TextView view = new TextView(owner);
            view.setTextSize(size); view.setTextColor(color);
            view.setIncludeFontPadding(false);
            return view;
        }
        State(Service service, boolean rightPanel) {
            owner = service;
            this.rightPanel = rightPanel;
            manager = (WindowManager) service.getSystemService(Context.WINDOW_SERVICE);
            panel = new LinearLayout(service);
            panel.setOrientation(LinearLayout.VERTICAL);
            panel.setBackgroundColor(Color.rgb(8,19,35));
            panel.setPadding(dp(48), dp(36), dp(48), dp(36));
            clock = text(16, Color.rgb(117,207,255));
            heading = text(28, Color.WHITE);
            heading.setPadding(0,dp(18),0,dp(28));
            body = text(17, Color.rgb(237,247,255));
            body.setLineSpacing(dp(4),1f);
            body.setEllipsize(TextUtils.TruncateAt.END); body.setMaxLines(22);
            panel.addView(clock);
            panel.addView(heading);
            panel.addView(body,new LinearLayout.LayoutParams(-1,0,1f));
            viewport = new StoryViewport(owner);
            storyViews = new LinearLayout(owner);
            storyViews.setOrientation(LinearLayout.VERTICAL);
            viewport.addView(storyViews, new FrameLayout.LayoutParams(-1, -2));
            panel.addView(viewport, new LinearLayout.LayoutParams(-1, 0, 1f));
            viewport.setVisibility(View.GONE);
            TextView footer = text(14, Color.rgb(130,153,173));
            footer.setText("Your programme returns automatically");
            footer.setPadding(0,dp(20),0,0); panel.addView(footer);
        }
        void update(String title, String message, int seconds, boolean useRightPanel) {
            MAIN.removeCallbacks(expiry);
            clock.setText(android.text.format.DateFormat.format("EEE, MMM d  ·  h:mm a", new java.util.Date()));
            NewsStack next = null;
            if (message != null && message.startsWith(NEWS_STACK_PREFIX)) {
                try {
                    next = new NewsStack(message);
                } catch (JSONException error) {
                    android.util.Log.w("DashboardOverlay", "Invalid ad news stack", error);
                    message = "";
                }
            }
            boolean geometryChanged = rightPanel != useRightPanel;
            rightPanel = useRightPanel;
            if (next == null) {
                current = null;
                storyViews.animate().cancel();
                viewport.setVisibility(View.GONE);
                heading.setVisibility(View.VISIBLE);
                body.setVisibility(View.VISIBLE);
                heading.setText(title == null || title.isEmpty() ? "While you wait" : title);
                body.setText(message == null ? "" : message);
            } else {
                heading.setVisibility(View.GONE);
                body.setVisibility(View.GONE);
                viewport.setVisibility(View.VISIBLE);
                displayStories(next, geometryChanged);
            }
            if (!attached) {
                manager.addView(panel, windowParams()); attached = true;
                IntentFilter filter = new IntentFilter(Intent.ACTION_SCREEN_OFF);
                filter.addAction("android.media.VOLUME_CHANGED_ACTION");
                filter.addAction("android.media.STREAM_MUTE_CHANGED_ACTION");
                if (Build.VERSION.SDK_INT >= 33) owner.registerReceiver(screenOff,filter,Context.RECEIVER_NOT_EXPORTED);
                else owner.registerReceiver(screenOff,filter);
                registered = true;
                acquireAudio(owner);
            } else if (geometryChanged) {
                manager.updateViewLayout(panel, windowParams());
            }
            MAIN.postDelayed(expiry,seconds*1000L);
        }

        WindowManager.LayoutParams windowParams() {
            WindowManager.LayoutParams params = new WindowManager.LayoutParams(
                -1,-1,WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE |
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                android.graphics.PixelFormat.OPAQUE);
            params.gravity = Gravity.TOP | Gravity.LEFT;
            if (rightPanel) {
                android.graphics.Point screen = new android.graphics.Point();
                manager.getDefaultDisplay().getRealSize(screen);
                params.x = Math.round(screen.x * 0.325f);
                params.width = screen.x - params.x;
                params.height = screen.y;
            }
            params.setTitle(rightPanel ? "Dashboard Ad Panel" : "Dashboard Fullscreen");
            return params;
        }

        void displayStories(NewsStack next, boolean geometryChanged) {
            boolean sameBreak = current != null && current.breakId.equals(next.breakId);
            if (sameBreak && next.sequence <= current.sequence) {
                if (geometryChanged) showStories(current);
                return;
            }
            boolean slides = sameBreak && next.sequence == current.sequence + 1 && !geometryChanged
                    && storyViews.getChildCount() > 1 && storyViews.getChildAt(0).getHeight() > 0;
            current = next;
            if (!slides) {
                showStories(next);
                return;
            }
            int distance = storyViews.getChildAt(0).getHeight();
            addStory(next.stories.optJSONObject(next.stories.length() - 1));
            storyViews.animate().translationY(-distance).setDuration(440).withEndAction(() -> {
                if (current == next && attached) showStories(next);
            }).start();
        }

        void showStories(NewsStack stack) {
            storyViews.animate().cancel();
            storyViews.setTranslationY(0);
            storyViews.removeAllViews();
            for (int i = 0; i < stack.stories.length(); i++) addStory(stack.stories.optJSONObject(i));
        }

        void addStory(JSONObject story) {
            LinearLayout row = new LinearLayout(owner);
            row.setOrientation(LinearLayout.VERTICAL);
            row.setPadding(0, dp(14), 0, dp(16));
            TextView title = text(24, Color.WHITE);
            title.setText(story.optString("title"));
            title.setMaxLines(3);
            title.setEllipsize(TextUtils.TruncateAt.END);
            row.addView(title);
            String summary = story.optString("summary");
            if (!summary.isEmpty()) {
                TextView detail = text(17, Color.rgb(237,247,255));
                detail.setText(summary);
                detail.setPadding(0, dp(6), 0, 0);
                detail.setLineSpacing(dp(3), 1f);
                row.addView(detail);
            }
            storyViews.addView(row, new LinearLayout.LayoutParams(-1, -2));
        }

        void close() {
            MAIN.removeCallbacks(expiry);
            current = null;
            storyViews.animate().cancel();
            try {
                if (registered) { owner.unregisterReceiver(screenOff); registered = false; }
                if (attached) { manager.removeView(panel); attached = false; }
            } finally {
                releaseAudio(owner);
                if (state == this) state = null;
            }
        }
    }
}
