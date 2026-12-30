import json, os, re, secrets, shutil, sqlite3, threading, time
from pathlib import Path
from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory

CHUNK = 4 * 1024 * 1024
TOKEN_TTL = 300
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10))}


def safe_name(name):
    name = re.split(r"[\\/]", name)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    stem, ext = os.path.splitext(name)
    if stem.split(".")[0].upper() in RESERVED:
        stem = "_" + stem
    return (stem[:80] + ext[:20]) or "file"


def unique(folder, name):
    path, n = folder / name, 1
    while path.exists():
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path


def create_app(data_dir, save_dir, ips, port):
    data, save = Path(data_dir), Path(save_dir)
    received, shared = save / "received", save / "shared"
    for d in (data, received, shared):
        d.mkdir(parents=True, exist_ok=True)
    db = data / "settings.db"

    def setting(key, value=None):
        con = sqlite3.connect(db)
        with con:
            con.execute("CREATE TABLE IF NOT EXISTS s(k TEXT PRIMARY KEY, v TEXT)")
            if value is not None:
                con.execute("REPLACE INTO s VALUES(?,?)", (key, value))
            row = con.execute("SELECT v FROM s WHERE k=?", (key,)).fetchone()
        con.close()
        return row[0] if row else None

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = CHUNK
    page = Path(__file__).parent / "templates" / "index.html"
    sessions, lock = {}, threading.Lock()
    pair = {}

    def new_token():
        pair.update(token=secrets.token_urlsafe(16), expires=time.time() + TOKEN_TTL)

    new_token()

    def ip():
        saved = setting("ip")
        return saved if saved in ips else ips[0]

    def is_host():
        return request.remote_addr == "127.0.0.1" and request.host.split(":")[0] in ("127.0.0.1", "localhost")

    def session():
        return sessions.get(request.cookies.get("sid", ""))

    def need_host():
        if not is_host():
            abort(403)

    def need_access():
        if not is_host() and not (session() or {}).get("ok"):
            abort(403)

    @app.before_request
    def guard():
        if request.host.split(":")[0] not in {"127.0.0.1", "localhost", *ips}:
            abort(403)
        if request.method != "GET" and request.headers.get("X-App") != "1":
            abort(403)

    @app.get("/")
    def index():
        return send_file(page)

    @app.get("/pair")
    def do_pair():
        with lock:
            if request.args.get("t") != pair["token"] or time.time() > pair["expires"]:
                return "انتهت صلاحية الرمز. امسح الرمز الجديد من الحاسوب.", 403
            sid = secrets.token_urlsafe(24)
            agent = request.user_agent.string
            label = next((x for x in ("iPhone", "iPad", "Android") if x in agent), "جهاز")
            sessions[sid] = {"id": secrets.token_hex(4), "name": f"{label} ({request.remote_addr})", "ok": False}
            new_token()
        res = Response(status=302, headers={"Location": "/"})
        res.set_cookie("sid", sid, httponly=True, samesite="Strict")
        return res

    def files(folder):
        return [{"name": p.name, "size": p.stat().st_size} for p in sorted(folder.iterdir())
                if p.is_file() and not p.name.startswith(".")]

    def state(host, sid):
        if host:
            if time.time() > pair["expires"]:
                new_token()
            return {"role": "host", "token": pair["token"], "ip": ip(), "ips": ips, "folder": str(save),
                    "devices": list(sessions.values()), "files": files(shared), "received": files(received)}
        s = sessions.get(sid)
        if not s:
            return {"role": "none"}
        return {"role": "phone", "ok": s["ok"], "files": files(shared) if s["ok"] else []}

    @app.get("/events")
    def events():
        host, sid = is_host(), request.cookies.get("sid", "")

        def stream():
            last = None
            yield "retry: 1000\n\n"
            for _ in range(30):  # ينتهي دورياً حتى لا تبقى الخيوط محجوزة
                now = json.dumps(state(host, sid), ensure_ascii=False)
                yield f"data: {now}\n\n" if now != last else ": ping\n\n"
                last = now
                time.sleep(1)

        return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.get("/qr.svg")
    def qr():
        need_host()
        import io, qrcode
        from qrcode.image.svg import SvgPathImage
        out = io.BytesIO()
        qrcode.make(f"http://{ip()}:{port}/pair?t={pair['token']}", image_factory=SvgPathImage).save(out)
        return Response(out.getvalue(), mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.post("/api/ip")
    def set_ip():
        need_host()
        value = request.get_json().get("ip")
        if value not in ips:
            abort(400)
        setting("ip", value)
        return jsonify(ok=True)

    @app.post("/api/device/<did>/<action>")
    def device(did, action):
        need_host()
        for sid, s in list(sessions.items()):
            if s["id"] == did:
                if action == "approve":
                    s["ok"] = True
                else:
                    sessions.pop(sid)
        return jsonify(ok=True)

    def part_path(uid):
        need_access()
        if not re.fullmatch(r"[a-z0-9-]{1,64}", uid):
            abort(400)
        owner = "host" if is_host() else session()["id"]
        folder = shared if is_host() else received
        return folder, folder / f".{owner}-{uid}.part"

    @app.get("/api/upload/<uid>")
    def offset(uid):
        _, part = part_path(uid)
        return jsonify(offset=part.stat().st_size if part.exists() else 0)

    @app.put("/api/upload/<uid>")
    def upload(uid):
        folder, part = part_path(uid)
        size = request.args.get("size", type=int)
        start = request.args.get("offset", type=int)
        if size is None or start is None or size < 0:
            abort(400)
        body = request.get_data()
        with lock:
            have = part.stat().st_size if part.exists() else 0
            if start != have:
                return jsonify(offset=have), 409
            if have + len(body) > size or (not body and size):
                abort(400)
            if shutil.disk_usage(folder).free < size - have:
                abort(507)
            with part.open("ab") as f:
                f.write(body)
            have += len(body)
            if have == size:
                part.replace(unique(folder, safe_name(request.args.get("name", "file"))))
        return jsonify(offset=have, done=have == size)

    @app.delete("/api/upload/<uid>")
    def cancel(uid):
        part_path(uid)[1].unlink(missing_ok=True)
        return jsonify(ok=True)

    @app.get("/files/<path:name>")
    def download(name):
        need_access()
        if name.startswith("."):
            abort(404)
        return send_from_directory(shared, name, as_attachment=True, conditional=True)

    return app
