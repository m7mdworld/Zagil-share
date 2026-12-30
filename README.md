# أداة نقل الملفات المحلية

التشغيل (Windows مع Python):

    py -m pip install -r requirements.txt
    py app\main.py

بناء EXE: شغّل build.bat ثم افتح dist\FileTransfer\FileTransfer.exe.
عند سؤال جدار الحماية اسمح للشبكات الخاصة فقط.
تُحفظ الملفات في Downloads\FileTransfer.

لم يُنجز بعد: التحقق ببصمة SHA-256، وتغيير مجلد الحفظ من الواجهة.
الجلسات تنتهي عند إغلاق الأداة.
