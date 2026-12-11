"""Добавляет в Android-проект виджет плеера (и мост JS -> виджет).
  python scripts/add_widget.py android           # добавить
  python scripts/add_widget.py android --remove  # убрать (вернуть как было)
Виджет: обложка, название, исполнитель и кнопки «назад / играть / вперёд» в цвете приложения.
Кнопки шлют системные медиа-клавиши, их принимает медиа-сессия плеера (та же, что в уведомлении).
"""
import os, re, sys, shutil

root = sys.argv[1] if len(sys.argv) > 1 else 'android'
remove = '--remove' in sys.argv
app = os.path.join(root, 'app', 'src', 'main')
res = os.path.join(app, 'res')
manifest = os.path.join(app, 'AndroidManifest.xml')
S, E = '<!-- offbeat-widget -->', '<!-- /offbeat-widget -->'

def find_main():
    for d, _, fs in os.walk(os.path.join(app, 'java')):
        if 'MainActivity.java' in fs:
            return os.path.join(d, 'MainActivity.java')
    raise SystemExit('MainActivity.java не найден')

main_java = find_main()
pkg_dir = os.path.dirname(main_java)
orig = main_java + '.orig'
pkg = re.search(r'^package\s+([\w.]+);', open(main_java, encoding='utf-8').read(), re.M).group(1)

files = {
 os.path.join(pkg_dir, 'WidgetBridge.java'): f'''package {pkg};

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "WidgetBridge")
public class WidgetBridge extends Plugin {{
    @PluginMethod
    public void update(PluginCall call) {{
        final Context c = getContext();
        SharedPreferences sp = c.getSharedPreferences("offbeat_widget", Context.MODE_PRIVATE);
        SharedPreferences.Editor e = sp.edit();
        e.putString("title", call.getString("title", ""));
        e.putString("artist", call.getString("artist", ""));
        Boolean playing = call.getBoolean("playing", false);
        e.putBoolean("playing", playing != null && playing);
        String color = call.getString("color", "");
        try {{
            if (color != null && color.length() > 0) e.putInt("color", Color.parseColor(color));
        }} catch (Exception ex) {{
            // неверный цвет: оставляем прежний
        }}
        final String cover = call.getString("cover", "");
        final String b64 = call.getString("coverB64", "");
        String key = "";
        if (cover != null && cover.length() > 0) key = cover;
        else if (b64 != null && b64.length() > 0) key = "b64:" + b64.hashCode();
        final String k = key;
        boolean changed = !k.equals(sp.getString("coverKey", ""));
        e.putString("coverKey", k);
        e.apply();
        if (changed) PlayerWidget.clearCover(c);
        PlayerWidget.refresh(c);
        if (changed && k.length() > 0) {{
            new Thread(new Runnable() {{
                @Override
                public void run() {{
                    PlayerWidget.saveCover(c, cover, b64, k);
                    PlayerWidget.refresh(c);
                }}
            }}).start();
        }}
        call.resolve();
    }}
}}
''',
 os.path.join(pkg_dir, 'PlayerWidget.java'): f'''package {pkg};

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.RectF;
import android.media.AudioManager;
import android.util.Base64;
import android.view.KeyEvent;
import android.widget.RemoteViews;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

public class PlayerWidget extends AppWidgetProvider {{
    static final String ACT = "{pkg}.WIDGET_KEY";

    @Override
    public void onUpdate(Context c, AppWidgetManager m, int[] ids) {{
        for (int id : ids) m.updateAppWidget(id, build(c));
    }}

    static File coverFile(Context c) {{
        return new File(c.getFilesDir(), "w_cover.png");
    }}

    static void clearCover(Context c) {{
        coverFile(c).delete();
    }}

    static Bitmap rounded(Bitmap b, float rad) {{
        Bitmap out = Bitmap.createBitmap(b.getWidth(), b.getHeight(), Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(out);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        cv.drawRoundRect(new RectF(0, 0, b.getWidth(), b.getHeight()), rad, rad, p);
        p.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.SRC_IN));
        cv.drawBitmap(b, 0, 0, p);
        return out;
    }}

    static Bitmap circle(int color, int size) {{
        Bitmap out = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(out);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(color);
        cv.drawCircle(size / 2f, size / 2f, size / 2f, p);
        return out;
    }}

    static void saveCover(Context c, String url, String b64, String key) {{
        try {{
            Bitmap src = null;
            if (b64 != null && b64.length() > 0) {{
                byte[] d = Base64.decode(b64, Base64.DEFAULT);
                src = BitmapFactory.decodeByteArray(d, 0, d.length);
            }} else if (url != null && url.startsWith("http")) {{
                HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
                h.setConnectTimeout(8000);
                h.setReadTimeout(8000);
                InputStream in = h.getInputStream();
                src = BitmapFactory.decodeStream(in);
                in.close();
                h.disconnect();
            }}
            if (src == null) return;
            SharedPreferences sp = c.getSharedPreferences("offbeat_widget", Context.MODE_PRIVATE);
            if (!key.equals(sp.getString("coverKey", ""))) return;
            int w = src.getWidth(), h2 = src.getHeight(), s = Math.min(w, h2);
            Bitmap sq = Bitmap.createBitmap(src, (w - s) / 2, (h2 - s) / 2, s, s);
            Bitmap r = rounded(Bitmap.createScaledBitmap(sq, 192, 192, true), 40f);
            FileOutputStream o = new FileOutputStream(coverFile(c));
            r.compress(Bitmap.CompressFormat.PNG, 100, o);
            o.close();
        }} catch (Exception ex) {{
            // обложка не загрузилась: останется заглушка
        }}
    }}

    static RemoteViews build(Context c) {{
        SharedPreferences p = c.getSharedPreferences("offbeat_widget", Context.MODE_PRIVATE);
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_player);
        String title = p.getString("title", "");
        String artist = p.getString("artist", "");
        int color = p.getInt("color", 0xFF22C55E);
        v.setTextViewText(R.id.w_title, title.isEmpty() ? "Offbeat" : title);
        v.setTextViewText(R.id.w_artist, artist.isEmpty() ? "Нажмите, чтобы открыть" : artist);
        v.setImageViewResource(R.id.w_play, p.getBoolean("playing", false) ? R.drawable.w_pause : R.drawable.w_play);
        v.setImageViewBitmap(R.id.w_playbg, circle(color, 128));
        File f = coverFile(c);
        Bitmap cb = f.exists() ? BitmapFactory.decodeFile(f.getAbsolutePath()) : null;
        if (cb == null) {{
            Bitmap ph = Bitmap.createBitmap(192, 192, Bitmap.Config.ARGB_8888);
            new Canvas(ph).drawColor((color & 0x00FFFFFF) | 0x99000000);
            cb = rounded(ph, 40f);
        }}
        v.setImageViewBitmap(R.id.w_cover, cb);
        v.setOnClickPendingIntent(R.id.w_prev, key(c, KeyEvent.KEYCODE_MEDIA_PREVIOUS));
        v.setOnClickPendingIntent(R.id.w_play, key(c, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE));
        v.setOnClickPendingIntent(R.id.w_next, key(c, KeyEvent.KEYCODE_MEDIA_NEXT));
        Intent open = new Intent(c, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent po = PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        v.setOnClickPendingIntent(R.id.w_text, po);
        v.setOnClickPendingIntent(R.id.w_cover, po);
        return v;
    }}

    static PendingIntent key(Context c, int code) {{
        Intent i = new Intent(c, PlayerWidget.class).setAction(ACT).putExtra("code", code);
        return PendingIntent.getBroadcast(c, code, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }}

    @Override
    public void onReceive(Context c, Intent i) {{
        super.onReceive(c, i);
        if (ACT.equals(i.getAction())) {{
            int code = i.getIntExtra("code", 0);
            AudioManager am = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
            if (am != null && code != 0) {{
                am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, code));
                am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, code));
            }}
        }}
    }}

    public static void refresh(Context c) {{
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        int[] ids = m.getAppWidgetIds(new ComponentName(c, PlayerWidget.class));
        for (int id : ids) m.updateAppWidget(id, build(c));
    }}
}}
''',
 os.path.join(res, 'layout', 'widget_player.xml'): '''<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    android:id="@+id/w_root"
    android:layout_width="match_parent"
    android:layout_height="match_parent"
    android:background="@drawable/w_bg"
    android:gravity="center_vertical"
    android:orientation="horizontal"
    android:padding="12dp">

    <ImageView
        android:id="@+id/w_cover"
        android:layout_width="58dp"
        android:layout_height="58dp"
        android:layout_marginRight="12dp"
        android:contentDescription="Обложка"
        android:scaleType="centerCrop" />

    <LinearLayout
        android:id="@+id/w_text"
        android:layout_width="0dp"
        android:layout_height="wrap_content"
        android:layout_weight="1"
        android:orientation="vertical">

        <TextView
            android:id="@+id/w_title"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:ellipsize="end"
            android:maxLines="1"
            android:text="Offbeat"
            android:textColor="#FFFFFF"
            android:textSize="15sp"
            android:textStyle="bold" />

        <TextView
            android:id="@+id/w_artist"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:layout_marginTop="2dp"
            android:ellipsize="end"
            android:maxLines="1"
            android:text="Нажмите, чтобы открыть"
            android:textColor="#A0A6AE"
            android:textSize="12sp" />
    </LinearLayout>

    <ImageButton
        android:id="@+id/w_prev"
        android:layout_width="38dp"
        android:layout_height="38dp"
        android:background="@null"
        android:contentDescription="Назад"
        android:padding="7dp"
        android:src="@drawable/w_prev" />

    <FrameLayout
        android:layout_width="48dp"
        android:layout_height="48dp"
        android:layout_marginLeft="2dp"
        android:layout_marginRight="2dp">

        <ImageView
            android:id="@+id/w_playbg"
            android:layout_width="match_parent"
            android:layout_height="match_parent"
            android:scaleType="fitXY" />

        <ImageButton
            android:id="@+id/w_play"
            android:layout_width="match_parent"
            android:layout_height="match_parent"
            android:background="@null"
            android:contentDescription="Играть или пауза"
            android:padding="12dp"
            android:src="@drawable/w_play" />
    </FrameLayout>

    <ImageButton
        android:id="@+id/w_next"
        android:layout_width="38dp"
        android:layout_height="38dp"
        android:background="@null"
        android:contentDescription="Вперёд"
        android:padding="7dp"
        android:src="@drawable/w_next" />
</LinearLayout>
''',
 os.path.join(res, 'xml', 'player_widget_info.xml'): '''<?xml version="1.0" encoding="utf-8"?>
<appwidget-provider xmlns:android="http://schemas.android.com/apk/res/android"
    android:initialLayout="@layout/widget_player"
    android:minWidth="250dp"
    android:minHeight="80dp"
    android:resizeMode="horizontal"
    android:updatePeriodMillis="0"
    android:widgetCategory="home_screen" />
''',
 os.path.join(res, 'drawable', 'w_bg.xml'): '''<?xml version="1.0" encoding="utf-8"?>
<shape xmlns:android="http://schemas.android.com/apk/res/android" android:shape="rectangle">
    <gradient
        android:angle="315"
        android:endColor="#FF0B0B0F"
        android:startColor="#FF22222B" />
    <corners android:radius="26dp" />
</shape>
''',
}
def icon(name, path):
    files[os.path.join(res, 'drawable', name + '.xml')] = f'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp" android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">
    <path android:fillColor="#FFFFFF" android:pathData="{path}" />
</vector>
'''
icon('w_play', 'M8 5v14l11-7z')
icon('w_pause', 'M6 19h4V5H6v14zm8-14v14h4V5h-4z')
icon('w_prev', 'M6 6h2v12H6zm3.5 6l8.5 6V6z')
icon('w_next', 'M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z')

receiver = f'''    {S}
    <receiver android:name=".PlayerWidget" android:exported="true" android:label="Offbeat">
        <intent-filter>
            <action android:name="android.appwidget.action.APPWIDGET_UPDATE" />
        </intent-filter>
        <meta-data android:name="android.appwidget.provider" android:resource="@xml/player_widget_info" />
    </receiver>
    {E}
'''
new_main = f'''package {pkg};

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {{
    @Override
    public void onCreate(Bundle savedInstanceState) {{
        registerPlugin(WidgetBridge.class);
        super.onCreate(savedInstanceState);
    }}
}}
'''

def strip_receiver(txt):
    return re.sub(r'[ \t]*' + re.escape(S) + r'.*?' + re.escape(E) + r'\n?', '', txt, flags=re.S)

old_files = [os.path.join(res, 'drawable', 'w_circle.xml')]
if remove:
    for f in list(files) + old_files:
        if os.path.exists(f): os.remove(f)
    if os.path.exists(orig):
        shutil.move(orig, main_java)
    t = open(manifest, encoding='utf-8').read()
    open(manifest, 'w', encoding='utf-8').write(strip_receiver(t))
    print('Виджет убран')
else:
    for f, content in files.items():
        os.makedirs(os.path.dirname(f), exist_ok=True)
        open(f, 'w', encoding='utf-8').write(content)
    if not os.path.exists(orig):
        shutil.copy(main_java, orig)
    open(main_java, 'w', encoding='utf-8').write(new_main)
    t = strip_receiver(open(manifest, encoding='utf-8').read())
    t, n = re.subn(r'</application>', receiver + '    </application>', t, count=1)
    assert n == 1, 'не нашёл </application> в манифесте'
    open(manifest, 'w', encoding='utf-8').write(t)
    print('Виджет добавлен, пакет', pkg)
