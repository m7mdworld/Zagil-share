import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))
from server import create_app, safe_name

H = {"X-App": "1"}
PHONE = {"REMOTE_ADDR": "192.168.1.20"}
BASE = "http://192.168.1.10:8765"


class AppTest(unittest.TestCase):
    def test_flow(self):
        tmp = Path(tempfile.mkdtemp())
        app = create_app(tmp / "d", tmp / "s", ["192.168.1.10"], 8765)
        host, phone = app.test_client(), app.test_client()
        def state():
            return next(c for c in host.get("/events").response if c.startswith(b"data:"))
        import json
        token = json.loads(state()[5:])["token"]
        kw = dict(base_url=BASE, environ_base=PHONE)
        self.assertEqual(phone.get(f"/pair?t={token}", **kw).status_code, 302)
        self.assertEqual(phone.get(f"/pair?t={token}", **kw).status_code, 403)
        url = "/api/upload/abc?size=6&name=../../x.txt"
        self.assertEqual(phone.put(url + "&offset=0", data=b"abc", headers=H, **kw).status_code, 403)
        did = json.loads(state()[5:])["devices"][0]["id"]
        host.post(f"/api/device/{did}/approve", headers=H)
        self.assertEqual(phone.put(url + "&offset=0", data=b"abc", headers=H, **kw).json["offset"], 3)
        self.assertEqual(phone.put(url + "&offset=0", data=b"abc", headers=H, **kw).status_code, 409)
        self.assertTrue(phone.put(url + "&offset=3", data=b"def", headers=H, **kw).json["done"])
        self.assertEqual((tmp / "s/received/x.txt").read_bytes(), b"abcdef")
        (tmp / "s/shared/a.bin").write_bytes(b"0123456789")
        r = phone.get("/files/a.bin", headers={"Range": "bytes=2-4"}, **kw)
        self.assertEqual((r.status_code, r.data), (206, b"234"))
        r.close()
        self.assertEqual(phone.get("/qr.svg", **kw).status_code, 403)
        self.assertEqual(host.get("/", base_url="http://evil.example").status_code, 403)

    def test_names(self):
        self.assertEqual(safe_name("..\\CON.txt"), "_CON.txt")
        self.assertEqual(safe_name("تقرير.pdf"), "تقرير.pdf")


if __name__ == "__main__":
    unittest.main()
