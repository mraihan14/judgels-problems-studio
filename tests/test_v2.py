import os, sys, io, json, time, tempfile
os.environ["STUDIO_WORKSPACE"] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); sys.path.insert(0, HERE)
import app as A
import studio_core as C, studio_publish as P
from mock_judgels import serve
from mock_v2 import make_mock_v2

ok = 0
def check(name, cond, extra=""):
    global ok
    if not cond: print("FAIL:", name, "\n", extra); sys.exit(1)
    ok += 1; print("  ok -", name)
def wait(job, t=90):
    t0 = time.time()
    while time.time() - t0 < t:
        d = c.get("/api/job/" + job).get_json()
        if d["state"] != "running": return d
        time.sleep(0.2)
    raise SystemExit("timeout")

c = A.app.test_client()
for path in ["/", "/courses", "/lessons", "/quizzes", "/problems", "/problems/new", "/monitor", "/settings"]:
    check("GET %s 200" % path, c.get(path).status_code == 200)

# --- contoh course
r = c.post("/api/examples/create", json={}).get_json(); check("buat course contoh", r["ok"], r)
cid = r["url"].split("/")[-1]
check("buat contoh dua kali ditolak", not c.post("/api/examples/create", json={}).get_json()["ok"])
for path in ["/", "/courses", "/lessons", "/quizzes", "/problems", "/courses/" + cid]:
    check("GET %s 200 (ada data)" % path, c.get(path).status_code == 200)
crs = C.load_doc(cid)
check("2 chapter x 3 entri", [len(ch["entries"]) for ch in crs["data"]["chapters"]] == [3, 3])
for ch in crs["data"]["chapters"]:
    for e in ch["entries"]:
        if e["kind"] == "problem":
            p = C.load_project(e["ref"]); check("soal contoh punya test case OK: " + p["title"], p["generated"] and not p["generated"]["failed"] and p["generated"]["cases"])
        for path in (["/lessons/%s"] if e["kind"] == "lesson" else ["/quizzes/%s"] if e["kind"] == "quiz" else ["/p/%s", "/p/%s/statement", "/p/%s/editorial", "/p/%s/publish", "/p/%s/cases", "/p/%s/generate"]):
            check("GET %s" % (path % e["ref"])[:40], c.get(path % e["ref"]).status_code == 200)

# --- media + konversi HTML
r = c.post("/api/media/" + cid, data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 20), "gambar.png")}, content_type="multipart/form-data").get_json()
check("upload media", r["ok"] and r["location"] == "/media/%s/gambar.png" % cid)
check("media tersaji", c.get(r["location"]).status_code == 200)
check("tipe .exe ditolak", not c.post("/api/media/" + cid, data={"file": (io.BytesIO(b"MZ"), "a.exe")}, content_type="multipart/form-data").get_json()["ok"])
html = '<p><img src="/media/%s/gambar.png"></p><pre class="language-cpp"><code>int x = 1 &lt; 2;</code></pre><iframe src="//www.youtube.com/embed/abc"></iframe><audio controls src="http://localhost:5050/media/%s/a.mp3"></audio>' % (cid, cid)
out, used = C.to_judgels_html(html, cid)
check("media -> render/", 'src="render/gambar.png"' in out and 'src="render/a.mp3"' in out and used == ["gambar.png", "a.mp3"], out)
check("kode -> <pre data-lang>", '<pre data-lang="cpp">int x = 1 &lt; 2;</pre>' in out)
check("youtube // -> https://", 'src="https://www.youtube.com/embed/abc"' in out)

# --- publish course ke mock
mock = make_mock_v2({"contests": []}); srv, port = serve(mock)
d = c.post("/api/publish/course/" + cid, json={}).get_json(); check("publish tanpa koneksi ditolak", not d["ok"])
d = c.post("/api/settings", json={"url": "127.0.0.1:%d" % port, "username": "superadmin", "password": "salah"}).get_json(); check("koneksi password salah ditolak", not d["ok"])
d = c.post("/api/settings", json={"url": "127.0.0.1:%d" % port, "username": "superadmin", "password": "superadmin123", "language": "id-ID"}).get_json(); check("koneksi OK", d["ok"], d)
check("password tidak ada di settings.json", "superadmin123" not in C.SETTINGS_FILE.read_text())
res = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"])
check("publish course sukses", res["state"] == "done", "\n".join(l["msg"] for l in res["log"]))
S = mock.S
check("2 lesson, 2 chapter, 1 course", len(S["lessons"]) == 2 and len(S["chapters"]) == 2 and len(S["courses"]) == 1)
check("4 problem (2 bundle + 2 programming)", len(S["problems"]) == 4 and sorted(p["engine"] for p in S["problems"].values()) == ["Batch", "BatchWithSubtasks", "Bundle", "Bundle"])
bund = [j for j, p in S["problems"].items() if p["engine"] == "Bundle"]
types = sorted(i["type"] for j in bund for i in S["items"][j].values())
check("item bundle: 2 MC, 3 isian, 2 esai", types == ["ESSAY", "ESSAY", "MULTIPLE_CHOICE", "MULTIPLE_CHOICE", "SHORT_ANSWER", "SHORT_ANSWER", "SHORT_ANSWER"], types)
sa = next(i["config"] for j in bund for i in S["items"][j].values() if i["type"] == "SHORT_ANSWER" and "cout" in i["config"]["gradingRegex"])
import re
check("regex isian singkat: cocok 'cout'/'COUT'/'std::cout', tolak 'printf'", all(re.fullmatch(sa["gradingRegex"].replace("(?i)", "", 1), x, re.I) for x in ["cout", "COUT", "std::cout"]) and not re.fullmatch(sa["gradingRegex"].replace("(?i)", "", 1), "printf", re.I) and sa["gradingRegex"].startswith("(?i)"), sa)
mc = next(i["config"] for j in bund for i in S["items"][j].values() if i["type"] == "MULTIPLE_CHOICE")
check("pilihan ganda: tepat satu benar + skor/penalti", sum(ch["isCorrect"] for ch in mc["choices"]) == 1 and mc["score"] == 4.0 and mc["penalty"] == -1.0)
check("ulasan (editorial) terkirim untuk 2 kuis + 2 soal", sum(1 for e in S["editorials"].values() if e["text"]) == 4)
lsn = next(l for l in S["lessons"].values() if "Pertamamu" in l["statement"]["title"])
check("materi: kode jadi pre data-lang, tabel & spoiler utuh", '<pre data-lang="cpp">' in lsn["statement"]["text"] and "<table" in lsn["statement"]["text"] and 'class="spoiler"' in lsn["statement"]["text"] and len(lsn["commits"]) == 1)
ch1 = list(S["chapters"].values())[0]
check("chapter 1: alias A (materi), B & C (kuis, soal) satu urutan", [x["alias"] for x in ch1["lessons"]] == ["A"] and sorted(x["alias"] for x in ch1["problems"]) == ["B", "C"] and sorted(x["type"] for x in ch1["problems"]) == ["BUNDLE", "PROGRAMMING"], ch1)
crsm = list(S["courses"].values())[0]
check("course: slug, deskripsi HTML, alias chapter 01/02", crsm["slug"] == "contoh-dasar-cpp" and "<strong>materi</strong>" in crsm["description"] and [x["alias"] for x in crsm["chapters"]] == ["01", "02"], crsm)
check("link course tersimpan", C.load_doc(cid)["remote"]["link"].endswith("/courses/contoh-dasar-cpp"))
n_calls = len(S["calls"])
res = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"])
check("publish ulang tanpa perubahan: tidak membuat entitas baru", res["state"] == "done" and len(S["lessons"]) == 2 and len(S["chapters"]) == 2 and len(S["courses"]) == 1 and len(S["problems"]) == 4, "\n".join(l["msg"] for l in res["log"]))
check("publish ulang melewati isi yang tidak berubah", sum("tidak berubah" in l["msg"] for l in res["log"]) == 6, [l["msg"] for l in res["log"]])
# ubah materi -> hanya materi itu yang dikirim ulang
les = C.load_doc(crs["data"]["chapters"][0]["entries"][0]["ref"]); les["data"]["html"] += "<p>tambahan</p>"; C.save_doc(les)
res = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"])
check("edit satu materi -> hanya itu yang diperbarui", sum("tidak berubah" in l["msg"] for l in res["log"]) == 5 and "tambahan" in next(l for l in S["lessons"].values() if "Pertamamu" in l["statement"]["title"])["statement"]["text"], [l["msg"] for l in res["log"]])
# kuis tidak lengkap
qz = C.load_doc(crs["data"]["chapters"][0]["entries"][1]["ref"]); qz["data"]["items"][0]["choices"][1]["correct"] = False; qz["data"]["items"][0]["choices"][0]["correct"] = False; qz["data"]["items"][0]["choices"][2]["correct"] = False; qz["data"]["items"][0]["choices"][3]["correct"] = False; C.save_doc(qz)
res = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"])
check("kuis tanpa jawaban benar ditolak dengan pesan jelas", res["state"] == "error" and any("belum ada opsi yang ditandai benar" in l["msg"] for l in res["log"]), [l["msg"] for l in res["log"]])
info = c.get("/api/courses/%s/info" % cid).get_json()["info"]
check("info course menandai masalah kuis", any(v["issue"] and "benar" in v["issue"] for v in info.values()))

# --- API dokumen
d = c.post("/api/docs", json={"kind": "lesson", "title": "Materi Uji"}).get_json(); check("buat materi", d["ok"])
did = d["doc"]["id"]
d = c.put("/api/docs/" + did, json={"title": "Materi Uji 2", "data": {"html": "<p>halo</p>", "evil": 1}}).get_json(); check("simpan materi", d["ok"] and C.load_doc(did)["data"] == {"html": "<p>halo</p>"})
check("kind salah ditolak", not c.post("/api/docs", json={"kind": "x", "title": "abc"}).get_json()["ok"])
check("slug course tidak valid ditolak", not c.post("/api/docs", json={"kind": "course", "title": "Abc", "slug": "a b"}).get_json()["ok"])
check("id tidak valid -> 404", c.get("/lessons/..%2f..%2fx").status_code == 404 and c.put("/api/docs/zzz", json={}).status_code == 404)
d = c.put("/api/docs/" + cid, json={"data": {"description": "", "chapters": [{"name": "X", "entries": [{"kind": "hack", "ref": "a"}, {"kind": "lesson", "ref": did}]}]}}).get_json()
check("entri course tak dikenal dibuang", len(C.load_doc(cid)["data"]["chapters"][0]["entries"]) == 1)
check("hapus contoh", c.post("/api/examples/delete", json={}).get_json()["deleted"] == 7 and not any(x.get("example") for x in C.list_docs()))
check("data non-contoh tetap ada", C.load_doc(did)["title"] == "Materi Uji 2")

print("\nSEMUA %d CEK v2 LULUS" % ok)
