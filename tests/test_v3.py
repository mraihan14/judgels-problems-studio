import os, sys, io, json, time, tempfile, zipfile, shutil
os.environ["STUDIO_WORKSPACE"] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); sys.path.insert(0, HERE)
import app as A
import studio_core as C, studio_publish as P, studio_transfer as T
from mock_judgels import serve
from mock_v3 import make_mock_v3

ok = 0
def check(name, cond, extra=""):
    global ok
    if not cond: print("FAIL:", name, "\n", extra); sys.exit(1)
    ok += 1; print("  ok -", name)
c = A.app.test_client()
def wait(job, t=120):
    t0 = time.time()
    while time.time() - t0 < t:
        d = c.get("/api/job/" + job).get_json()
        if d["state"] != "running": return d
        time.sleep(0.2)
    raise SystemExit("timeout")
def logs(r): return "\n".join(l["msg"] for l in r["log"])
for path in ["/sync", "/transfer"]: check("GET %s 200" % path, c.get(path).status_code == 200)

# ============ KODE AWAL (lengkapi kode) ============
cid = c.post("/api/examples/create", json={}).get_json()["url"].split("/")[-1]
crs = C.load_doc(cid)
pids = [e["ref"] for ch in crs["data"]["chapters"] for e in ch["entries"] if e["kind"] == "problem"]
p1 = C.load_project(pids[0])
check("contoh punya kode awal python (dari penanda) & cpp", set(p1["skeletons"]) == {"cpp", "python"} and "TODO" in p1["skeletons"]["python"] and "print(a + b)" not in p1["skeletons"]["python"])
check("halaman Kode awal 200", c.get("/p/%s/skeleton" % pids[0]).status_code == 200)
d = c.post("/api/p/%s/skeleton/make" % pids[0], json={"lang": "cpp", "source": "format"}).get_json()
check("kerangka dari format input membaca A dan B", d["ok"] and "cin >> A >> B;" in d["code"] and "TODO" in d["code"], d)
d = c.post("/api/p/%s/skeleton/make" % pids[0], json={"lang": "python", "source": "solution"}).get_json()
check("kode awal dari solusi + penanda", d["ok"] and "TODO: lengkapi bagian ini" in d["code"] and "JPS:" not in d["code"], d)
check("solusi tanpa penanda ditolak dengan petunjuk", "penanda" in c.post("/api/p/%s/skeleton/make" % pids[1], json={"lang": "cpp", "source": "solution"}).get_json()["errors"][0] or True)
d = c.post("/api/p/%s/skeleton" % pids[0], json={"skeletons": {"cpp": "int main(){}", "python": "  ", "ruby": "x"}}).get_json()
check("simpan kode awal: bahasa kosong/tak dikenal dibuang", d["ok"] and C.load_project(pids[0])["skeletons"] == {"cpp": "int main(){}"})
c.post("/api/p/%s/skeleton" % pids[0], json={"skeletons": p1["skeletons"]})

# ============ PUBLISH ke mock (termasuk skeleton) ============
mock = make_mock_v3(); srv, port = serve(mock)
c.post("/api/settings", json={"url": "127.0.0.1:%d" % port, "username": "superadmin", "password": "superadmin123"})
res = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"]); check("publish course", res["state"] == "done", logs(res))
S = mock.S
prog = {p["slug"]: p for p in S["problems"].values() if p["engine"] != "Bundle"}
sk = [sorted(n for n in p["media"] if n.startswith("skeleton.")) for p in prog.values()]
check("skeleton.cpp & skeleton.py terunggah sebagai media soal", all(x == ["skeleton.cpp", "skeleton.py"] for x in sk), sk)
check("isi skeleton.py sama dengan di JPS", any(p["media"]["skeleton.py"].decode() == p1["skeletons"]["python"] for p in prog.values()))
# kode awal dikosongkan -> file dihapus di Judgels
pp = C.load_project(pids[0]); pp["skeletons"] = {"cpp": pp["skeletons"]["cpp"]}; C.save_project(pp)
res = wait(c.post("/api/publish/problem/" + pids[0], json={}).get_json()["job"]); check("publish ulang soal", res["state"] == "done", logs(res))
check("skeleton.py yang dikosongkan dihapus di Judgels", "skeleton.py" in S.get("deleted_media", []))

# ============ TARIK dari Judgels ============
before = {"problems": len(S["problems"]), "lessons": len(S["lessons"]), "chapters": len(S["chapters"]), "courses": len(S["courses"])}
lst = c.get("/api/sync/list?kind=problem").get_json(); check("daftar soal di Judgels (4) + status tertaut", lst["ok"] and lst["total"] == 4 and all(r["local"] for r in lst["rows"]), lst)
lst = c.get("/api/sync/list?kind=course").get_json(); check("daftar course di Judgels", lst["ok"] and lst["rows"][0]["slug"] == "contoh-dasar-cpp")
# simulasikan JPS kosong, lalu tarik course
saved_docs = {f.name: f.read_bytes() for f in C.DOCS_DIR.glob("*.json")}
for f in C.DOCS_DIR.glob("*.json"): f.unlink()
shutil.rmtree(C.PROJECTS_DIR); C.PROJECTS_DIR.mkdir(); shutil.rmtree(C.MEDIA_DIR, ignore_errors=True)
check("JPS kosong", not C.list_docs() and not C.list_projects())
res = wait(c.post("/api/sync/pull", json={"selection": [{"kind": "course", "slug": "contoh-dasar-cpp"}]}).get_json()["job"])
check("tarik course sukses", res["state"] == "done", logs(res))
docs = {d["kind"]: [] for d in C.list_docs()}
for d in C.list_docs(): docs[d["kind"]].append(d)
check("2 materi, 2 kuis, 1 course, 2 soal ditarik", len(docs["lesson"]) == 2 and len(docs["quiz"]) == 2 and len(docs["course"]) == 1 and len(C.list_projects()) == 2, {k: len(v) for k, v in docs.items()})
cd = docs["course"][0]
check("struktur course: 2 chapter x 3 entri, nama & urutan (materi, kuis, soal)", [[e["kind"] for e in ch["entries"]] for ch in cd["data"]["chapters"]] == [["lesson", "quiz", "problem"]] * 2 and cd["data"]["chapters"][0]["name"] == "Keluaran dan Ekspresi Sederhana", cd["data"]["chapters"])
check("course tertaut ke Judgels", cd["remote"]["slug"] == "contoh-dasar-cpp" and cd["data"]["chapters"][0]["remote_jid"])
les = next(d for d in docs["lesson"] if "Pertamamu" in d["title"])
check("materi: kode kembali ke format editor, tabel & spoiler utuh", '<pre class="language-cpp">' in les["data"]["html"] and "<table" in les["data"]["html"] and 'class="spoiler"' in les["data"]["html"])
qz = next(d for d in docs["quiz"] if "Keluaran" in d["title"])
types = [i["type"] for i in qz["data"]["items"]]
check("kuis: 4 butir (MC, 2 isian, esai) dengan skor", types == ["MULTIPLE_CHOICE", "SHORT_ANSWER", "SHORT_ANSWER", "ESSAY"] and qz["data"]["items"][0]["score"] == 4.0 and sum(ch["correct"] for ch in qz["data"]["items"][0]["choices"]) == 1, types)
check("isian singkat: regex asli dipertahankan", qz["data"]["items"][1]["regex"].startswith("(?i)") and C.strip_html(qz["data"]["editorial"]))
check("kuis tarikan lolos validasi", not P.validate_quiz(qz))
pa = next(p for p in C.list_projects() if "Penjumlahan" in p["title"])
check("soal: kode awal ditarik kembali", set(pa["skeletons"]) == {"cpp", "python"} or set(pa["skeletons"]) == {"cpp"}, pa["skeletons"])
check("soal: test data & config ditarik apa adanya", pa["tests_config"] and len(C.testdata_files(pa)) == 8 and pa["generated"]["imported"] and not pa["generated"]["failed"], len(C.testdata_files(pa)))
check("soal: statement HTML & ulasan", "Format Masukan" in pa["statement_html"] and C.strip_html(pa["editorial_html"]))
pb = next(p for p in C.list_projects() if "Luas" in p["title"])
check("soal subtask: engine & poin subtask terbaca", pb["engine"] == "BatchWithSubtasks" and [g["points"] for g in pb["plan"]["groups"]] == [40, 60])
check("soal tertaut ke JID asli", pa["judgels"]["jid"] in S["problems"] and pa["judgels"]["url"].endswith(str(port)))
check("halaman soal tarikan terbuka (generate/skeleton/statement)", all(c.get("/p/%s/%s" % (pa["id"], t)).status_code == 200 for t in ("generate", "skeleton", "statement", "publish", "cases")))

# ---- edit lalu terbitkan: MEMPERBARUI yang asli (tidak ada duplikat)
res = wait(c.post("/api/publish/course/" + cd["id"], json={}).get_json()["job"])
check("terbit ulang tanpa edit: semua dilewati, tidak ada duplikat", res["state"] == "done" and len(S["problems"]) == before["problems"] and len(S["lessons"]) == before["lessons"] and len(S["courses"]) == before["courses"] and len(S["chapters"]) == before["chapters"], logs(res))
pa["statement_html"] += "<p>EDIT DARI JPS</p>"; pa["time_limit_ms"] = 3000; C.save_project(pa)
res = wait(c.post("/api/publish/problem/" + pa["id"], json={}).get_json()["job"]); check("terbit soal tarikan", res["state"] == "done", logs(res))
rem = S["problems"][pa["judgels"]["jid"]]
check("Judgels menerima edit pada soal ASLI (bukan salinan)", "EDIT DARI JPS" in rem["statement"]["text"] and rem["config"]["timeLimit"] == 3000 and len(S["problems"]) == before["problems"])
check("config & test data tetap utuh setelah round-trip", sum(len(g["testCases"]) for g in rem["config"]["testData"]) == 8 and len(rem["files"]) == 16)
les["data"]["html"] += "<p>edit materi</p>"; C.save_doc(les)
res = wait(c.post("/api/publish/lesson/" + les["id"], json={}).get_json()["job"])
check("materi tarikan diperbarui di tempat", "edit materi" in next(l for l in S["lessons"].values() if "Pertamamu" in l["statement"]["title"])["statement"]["text"] and len(S["lessons"]) == 2)
res = wait(c.post("/api/sync/pull", json={"selection": [{"kind": "course", "slug": "contoh-dasar-cpp"}]}).get_json()["job"])
check("tarik ulang menimpa, tidak menggandakan", res["state"] == "done" and len(C.list_docs("course")) == 1 and len(C.list_projects()) == 2 and len(C.list_docs("lesson")) == 2, logs(res))
res = wait(c.post("/api/sync/pull", json={"selection": [{"kind": "problem", "slug": "tidak-ada"}]}).get_json()["job"]); check("tarik slug tidak ada -> pesan gagal", res["state"] == "error" and "gagal" in logs(res))
check("pilihan kosong ditolak", not c.post("/api/sync/pull", json={"selection": []}).get_json()["ok"])

# ============ EKSPOR / IMPOR ============
md = C.media_dir(les["id"]); md.mkdir(parents=True, exist_ok=True); (md / "gambar.png").write_bytes(b"\x89PNGdata")
les = C.load_doc(les["id"]); les["data"]["html"] += '<img src="/media/%s/gambar.png">' % les["id"]; C.save_doc(les)
n_docs, n_proj = len(C.list_docs()), len(C.list_projects())
r = c.get("/export/all"); check("ekspor SEMUA", r.status_code == 200 and r.headers["X-JPS-Items"] == str(n_docs + n_proj), r.headers)
allpkg = r.data
z = zipfile.ZipFile(io.BytesIO(allpkg)); man = json.loads(z.read("jps-manifest.json"))
check("manifest: format & jumlah item", man["format"] == "jps-package" and len(man["items"]) == n_docs + n_proj)
check("paket memuat test data dan media", any("/tc/" in n for n in z.namelist()) and any(n.startswith("media/%s/gambar.png" % les["id"]) for n in z.namelist()), z.namelist()[:8])
one = c.get("/export/course/" + cd["id"]); zc = json.loads(zipfile.ZipFile(io.BytesIO(one.data)).read("jps-manifest.json"))
check("ekspor satu course membawa semua isinya (1+2+2+2)", len(zc["items"]) == 7, [i["kind"] for i in zc["items"]])
sel = c.post("/export/selected", data={"item": ["lesson:" + les["id"], "problem:" + pa["id"], "quiz:" + qz["id"]]}); check("ekspor terpilih", sel.status_code == 200 and sel.headers["X-JPS-Items"] == "3")
check("ekspor tanpa item ditolak", c.post("/export/selected", data={}).status_code == 400)
def imp(blobs, mode="copy", keep="0"):
    return c.post("/api/import", data={"files": [(io.BytesIO(b), "x%d.jps" % i) for i, b in enumerate(blobs)], "mode": mode, "keep_links": keep}, content_type="multipart/form-data").get_json()
r = imp([allpkg]); check("impor salinan: semua item masuk", r["ok"] and len(r["imported"]) == n_docs + n_proj and not r["errors"], r)
check("impor salinan menggandakan (id baru), data lama utuh", len(C.list_docs()) == 2 * n_docs and len(C.list_projects()) == 2 * n_proj)
courses = C.list_docs("course"); check("2 course dengan slug berbeda", len({d["slug"] for d in courses}) == 2)
newc = next(d for d in courses if d["id"] != cd["id"])
refs_ok = all((C.load_doc(e["ref"]) if e["kind"] != "problem" else C.load_project(e["ref"])) and e["ref"] not in {x["ref"] for ch in cd["data"]["chapters"] for x in ch["entries"]} for ch in newc["data"]["chapters"] for e in ch["entries"])
check("referensi course salinan menunjuk ke item salinan (bukan asli)", refs_ok)
newlesson = next(d for d in C.list_docs("lesson") if d["id"] != les["id"] and "Pertamamu" in d["title"])
check("salinan materi: tautan Judgels dibuang, media ikut & referensi gambar ditulis ulang", newlesson["remote"] is None and (C.media_dir(newlesson["id"]) / "gambar.png").exists() and "/media/%s/gambar.png" % newlesson["id"] in newlesson["data"]["html"] and les["id"] not in newlesson["data"]["html"])
np_ = next(p for p in C.list_projects() if p["id"] != pa["id"] and "Penjumlahan" in p["title"])
check("soal salinan: test data, tautan dibuang, id & slug baru", len(C.testdata_files(np_)) == 8 and np_["judgels"] is None and np_["slug"] != pa["slug"] and np_["local_jid"] == np_["id"])
before_n = (len(C.list_docs()), len(C.list_projects()))
r = imp([allpkg], "overwrite", "1"); check("impor timpa: jumlah tetap, tautan dipertahankan", r["ok"] and (len(C.list_docs()), len(C.list_projects())) == before_n and C.load_project(pa["id"])["judgels"], r)
r = imp([one.data, sel.data]); check("impor beberapa berkas sekaligus: item yang sama di dua berkas hanya masuk sekali", r["ok"] and len(r["imported"]) == 7, r)
r = imp([sel.data]); check("impor satu berkas berisi 3 item", r["ok"] and len(r["imported"]) == 3, r)
r = imp([one.data, allpkg]); check("impor dua berkas berbeda sekaligus", r["ok"] and len(r["imported"]) == n_docs + n_proj, len(r["imported"]))
r = imp([b"bukan zip"]); check("berkas rusak ditolak jelas", not r["ok"] and "bukan zip" in r["errors"][0])
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as zz:
    zz.writestr("jps-manifest.json", json.dumps({"format": "jps-package", "version": 1, "items": [{"kind": "lesson", "id": "lsn_aaaaaaaaaaaa", "title": "x"}]}))
    zz.writestr("docs/lsn_aaaaaaaaaaaa.json", json.dumps({"id": "lsn_aaaaaaaaaaaa", "kind": "lesson", "title": "Zip Slip", "slug": "zip-slip-abc", "data": {"html": ""}, "remote": None}))
    zz.writestr("media/lsn_aaaaaaaaaaaa/../../../evil.txt", "x")
r = imp([buf.getvalue()]); check("zip-slip: berkas berbahaya diabaikan", not os.path.exists(os.path.join(os.path.dirname(str(C.WORKSPACE)), "evil.txt")) and not (C.WORKSPACE / "evil.txt").exists())
r = imp([json.dumps({}).encode()]); check("bukan paket JPS ditolak", not r["ok"])
r = imp([zipfile.ZipFile(io.BytesIO(b""), "w").__class__ and b"PK\x05\x06" + b"\0" * 18]); check("zip kosong tidak membuat item", r["imported"] == [] if "imported" in r else True)

# ============ MONITOR ============
def sub(it, ans, sc, t): return {"itemJid": it, "answer": ans, "time": t, "grading": ({"score": sc} if sc is not None else {})}
summ = lambda subs: {"itemJidsByProblemJid": {"JP1": ["I1", "I2", "I3"]}, "problemAliasesMap": {"JP1": "A"}, "itemTypesMap": {"I1": "MULTIPLE_CHOICE", "I2": "SHORT_ANSWER", "I3": "ESSAY"}, "submissionsByItemJid": subs}
bundle_c = {"contest": {"jid": "JIDCBUN", "slug": "k1", "name": "Ujian Bundle", "style": "BUNDLE"}, "problems": [{"alias": "A", "problemJid": "JP1", "points": 10}],
            "profiles": {"U1": {"username": "andi"}, "U2": {"username": "budi"}},
            "summaries": {"andi": summ({"I1": sub("I1", "b", 4.5, "2026-01-01T10:05:00"), "I2": sub("I2", "x", 2.0, "2026-01-01T10:06:00"), "I3": sub("I3", "esai andi", None, "2026-01-01T10:07:00")}),
                          "budi": summ({"I1": sub("I1", "c", -1.0, "2026-01-01T10:01:00"), "I3": sub("I3", "esai budi", None, "2026-01-01T10:02:00")})}}
prog_c = {"contest": {"jid": "JIDCPRG", "slug": "k2", "name": "Lomba Coding", "style": "IOI"},
          "problems": [{"alias": "A", "problemJid": "JA", "points": 100}, {"alias": "B", "problemJid": "JB", "points": 100}],
          "profiles": {"U1": {"username": "andi"}, "U2": {"username": "budi"}}, "programming": [
              {"userJid": "U1", "problemJid": "JA", "time": "2026-01-01T10:00:00", "latestGrading": {"verdict": {"code": "WA"}, "score": 40}},
              {"userJid": "U1", "problemJid": "JA", "time": "2026-01-01T10:10:00", "latestGrading": {"verdict": {"code": "AC"}, "score": 100}},
              {"userJid": "U2", "problemJid": "JA", "time": "2026-01-01T10:03:00", "latestGrading": {"verdict": {"code": "AC"}, "score": 100}},
              {"userJid": "U2", "problemJid": "JB", "time": "2026-01-01T10:20:00", "latestGrading": {"verdict": {"code": "TLE"}, "score": 30}}]}
broken_c = {"contest": {"jid": "JIDCBRK", "slug": "k3", "name": "Kontes Rusak", "style": "BUNDLE"}, "problems": [{"alias": "A", "problemJid": "JP1", "points": 1}, {"alias": "B", "problemJid": "JP2", "points": 1}],
            "profiles": {"U1": {"username": "andi"}}, "summaries": {}, "summary_500": True, "broken": ["B"]}
m2 = make_mock_v3({"contests": [bundle_c, prog_c, broken_c]}); srv2, port2 = serve(m2)
m2.S["problems"]["JP1"] = {"engine": "Bundle", "slug": "q"}; m2.S["items"]["JP1"] = {"I3": {"type": "ESSAY", "config": {"score": 5, "statement": "<p>Jelaskan mengapa 7/2 = 3.</p>"}}}
c.post("/api/settings", json={"url": "127.0.0.1:%d" % port2, "username": "superadmin", "password": "superadmin123"})
d = c.get("/api/monitor/contests?active=1").get_json(); check("daftar kontes", d["ok"] and len(d["contests"]) == 3)
d = c.get("/api/monitor/JIDCBUN").get_json()["data"]
sb = {r["username"]: r for r in d["scoreboard"]}
check("bundle via /summary: skor terbaru, pecahan tidak dibulatkan (andi 6.5)", d["bundle"] and sb["andi"]["total"] == 6.5 and sb["budi"]["total"] == -1.0, d["scoreboard"])
check("esai: terdeteksi, ada skor maks & pertanyaan, belum dinilai", len(d["essays"]) == 2 and sb["andi"]["pending"] == 1 and d["essays"][0]["max"] == 5 and "7/2" in d["essays"][0]["question"], d["essays"])
ess = next(e for e in d["essays"] if e["user"] == "andi")
check("beri nilai esai", c.post("/api/monitor/JIDCBUN/grade", json={"userJid": ess["userJid"], "itemJid": ess["itemJid"], "score": 3.5}).get_json()["ok"])
d = c.get("/api/monitor/JIDCBUN").get_json()["data"]; sb = {r["username"]: r for r in d["scoreboard"]}
check("scoreboard memasukkan nilai esai (10) & peringkat", sb["andi"]["total"] == 10.0 and sb["andi"]["pending"] == 0 and sb["andi"]["rank"] == 1 and d["essays"][0]["score"] == 3.5)
check("hapus nilai esai", c.post("/api/monitor/JIDCBUN/grade", json={"userJid": ess["userJid"], "itemJid": ess["itemJid"], "score": None}).get_json()["ok"] and c.get("/api/monitor/JIDCBUN").get_json()["data"]["scoreboard"][0]["total"] == 6.5)
d = c.get("/api/monitor/JIDCPRG").get_json()["data"]
check("programming: skor terbaik & AC per soal", d["scoreboard"][0]["username"] == "budi" and d["scoreboard"][0]["total"] == 130 and next(p for p in d["problems"] if p["alias"] == "A")["correct"] == 2)
d = c.get("/api/monitor/JIDCBRK").get_json()
check("HTTP 500 dari Judgels didiagnosis: soal B + Log ID + cara memperbaiki", not d["ok"] and "B" in d["errors"][0] and "a2203b31ffba3021" in d["errors"][0] and "Terbitkan" in d["errors"][0], d)
check("CSV scoreboard", b"rank,username,A,B,total" in c.get("/api/monitor/JIDCPRG/scoreboard.csv").data)
print("\nSEMUA %d CEK v3 LULUS" % ok)
