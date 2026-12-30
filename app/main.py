import os, socket, threading, webbrowser
from pathlib import Path
from waitress import serve
from server import CHUNK, create_app

PORT = 8765


def local_ips():
    found = []
    try:  # لا يرسل بيانات، يحدد فقط الواجهة الافتراضية
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.append(s.getsockname()[0])
    except OSError:
        pass
    found += socket.gethostbyname_ex(socket.gethostname())[2]
    return [x for x in dict.fromkeys(found) if not x.startswith("127.")] or ["127.0.0.1"]


if __name__ == "__main__":
    data = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FileTransfer"
    app = create_app(data, Path.home() / "Downloads" / "FileTransfer", local_ips(), PORT)
    print(f"الأداة تعمل: http://127.0.0.1:{PORT}\nأغلق هذه النافذة لإيقافها.")
    threading.Timer(1, webbrowser.open, [f"http://127.0.0.1:{PORT}"]).start()
    serve(app, host="0.0.0.0", port=PORT, threads=32, max_request_body_size=CHUNK + 1024)
