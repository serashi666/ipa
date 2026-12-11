"""Добавляет в AndroidManifest права для фоновой музыки и уведомления плеера."""
import sys, re
path = sys.argv[1] if len(sys.argv) > 1 else 'android/app/src/main/AndroidManifest.xml'
s = open(path, encoding='utf-8').read()
perms = ['FOREGROUND_SERVICE', 'FOREGROUND_SERVICE_MEDIA_PLAYBACK', 'POST_NOTIFICATIONS', 'WAKE_LOCK']
add = ''
for p in perms:
    if 'android.permission.%s"' % p not in s:
        add += '    <uses-permission android:name="android.permission.%s" />\n' % p
if add:
    s, n = re.subn(r'(\s*)<application', lambda m: '\n' + add.rstrip('\n') + m.group(0), s, count=1)
    assert n == 1, 'не нашёл <application> в манифесте'
open(path, 'w', encoding='utf-8').write(s)
print('Манифест обновлён:', path)
