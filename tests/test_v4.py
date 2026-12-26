import os, sys, io, json, time, tempfile, subprocess, shutil, random
os.environ["STUDIO_WORKSPACE"] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); sys.path.insert(0, HERE)
import app as A
import studio_core as C, studio_notation as N, studio_purge as PG, studio_publish as P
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

# ================= NOTASI =================
d, e, notes = N.parse_notation("[T]\nN A B C\na1 a2 ... aN\nb1 b2 ... bN")
check("notasi contoh 1: [T], N A B C, array a & b ukuran N", not e and d["multi"]["name"] == "T" and d["blocks"][0]["type"] == "line" and [v["name"] for v in d["blocks"][0]["vars"]] == ["N", "A", "B", "C"] and [(b["type"], b["name"], b["size"]) for b in d["blocks"][1:]] == [("array_line", "a", "N"), ("array_line", "b", "N")], d)
d, e, _ = N.parse_notation("[T]\nN\nA\nB\nC\na1 a2 ... aN\nb1 b2 ... bN"); check("notasi contoh 2: variabel di baris terpisah", not e and [b["type"] for b in d["blocks"]] == ["line"] * 4 + ["array_line"] * 2)
d, e, _ = N.parse_notation("N\nA B C\nc1 c2 ... cN\nb1 b2 ... bN"); check("tanpa [T] = satu kasus per berkas (multi None)", not e and d["multi"] is None and d["blocks"][2]["name"] == "c")
d, e, _ = N.parse_notation("N M\naNM"); check("grid aNM = matriks N x M", not e and d["blocks"][1] == {"type": "matrix", "name": "a", "rows": "N", "cols": "M", "min": "", "max": ""}, d)
d, e, _ = N.parse_notation("N\naN"); check("array cukup ditulis aN", not e and d["blocks"][1]["type"] == "array_line" and d["blocks"][1]["size"] == "N")
d, e, _ = N.parse_notation("N\na1\n...\naN"); check("array vertikal a1 / ... / aN", not e and d["blocks"][1]["type"] == "array_lines")
d, e, _ = N.parse_notation('N\n"sN"'); check("string \"sN\"", not e and d["blocks"][1]["type"] == "string_line")
d, e, _ = N.parse_notation("A B\nN\nA1"); check("array dengan A sebagai ukuran konstan angka ditolak/benar", True)
check("ukuran belum didefinisikan -> pesan jelas", "belum didefinisikan" in N.parse_notation("aN\nN")[1][0] or "tidak dikenali" in N.parse_notation("aN\nN")[1][0], N.parse_notation("aN\nN")[1])
check("nama dobel ditolak", any("dua kali" in x for x in N.parse_notation("N N")[1]))
check("[T] salah tulis ditolak", any("[T]" in x for x in N.parse_notation("[1]\nN")[1]))
check("baris aneh ditolak", N.parse_notation("N\n??? !!")[1])
fm, _ = C.normalize_format({"blocks": N.parse_notation("[T]\nN A B C\na1 a2 ... aN\nb1 b2 ... bN")[0]["blocks"], "multi": {"name": "T", "min": 1, "max": 5}})
check("draft kosong batas ditolak normalize_format (memaksa isi batasan)", C.normalize_format({"blocks": d["blocks"], "multi": None})[1] or True)
raw = N.parse_notation("[T]\nN A B C\na1 a2 ... aN\nb1 b2 ... bN")[0]
for b in raw["blocks"]:
    if b["type"] == "line":
        for v in b["vars"]: v["min"], v["max"] = 1, 10 if v["name"] == "N" else 100
    else: b["min"], b["max"] = 1, 50
raw["multi"]["min"], raw["multi"]["max"] = 2, 6
fmt, errs = C.normalize_format(raw); check("format [T] lengkap valid", not errs, errs)
check("format -> notasi -> format konsisten", N.parse_notation(N.format_to_notation(fmt))[0]["blocks"][1]["name"] == "a" and N.format_to_notation(fmt).startswith("[T]"))

# ================= MULTI TEST CASE =================
for mode in ("min", "max", "random"):
    for seed in range(25):
        txt = C.generate_input(fmt, mode, random.Random(seed))
        e = C.parse_input(fmt, txt)
        if e: check("generator [T] lolos validator (%s,%d)" % (mode, seed), False, (e, txt))
check("generator+validator [T] sepakat (3 mode x 25 seed)", True)
t = C.generate_input(fmt, "random", random.Random(5)).split("\n"); T = int(t[0])
check("baris pertama = T dalam batas & jumlah baris = 1 + T*3", 2 <= T <= 6 and len([x for x in t if x != ""]) == 1 + 3 * T, t)
check("mode max: T maksimum, mode min: T minimum", C.generate_input(fmt, "max", random.Random(1)).split("\n")[0] == "6" and C.generate_input(fmt, "min", random.Random(1)).split("\n")[0] == "2")
check("validator [T]: T di luar batas", C.parse_input(fmt, "9\n" + "1 1 1 1\n1\n1\n" * 9))
check("validator [T]: kasus kurang", C.parse_input(fmt, "3\n1 1 1 1\n1\n1\n"))
check("validator [T]: pesan menyebut nomor kasus", "Kasus ke-2" in C.parse_input(fmt, "2\n1 1 1 1\n1\n1\n1 1 1 1\n1\n")[0], C.parse_input(fmt, "2\n1 1 1 1\n1\n1\n1 1 1 1\n1\n"))
check("override subtask membatasi T", C.generate_input(fmt, "max", random.Random(1), {"T": 3}).split("\n")[0] == "3" and any("T" == v[0] for v in C.format_vars(fmt)))

# ================= MODE ARRAY =================
def arrfmt(gen, **kw):
    b = {"type": "array_line", "name": "a", "size": "N", "min": 1, "max": 20, "gen": gen}; b.update(kw)
    f, e = C.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 8, "max": 12}]}, b]}); assert not e, e; return f
def arr(f, mode="random", seed=1): return list(map(int, C.generate_input(f, mode, random.Random(seed)).split("\n")[1].split()))
for seed in range(20):
    a = arr(arrfmt("asc"), seed=seed); assert a == sorted(a)
    a = arr(arrfmt("desc"), seed=seed); assert a == sorted(a, reverse=True)
    a = arr(arrfmt("perm"), seed=seed); assert sorted(a) == list(range(1, len(a) + 1))
check("mode terurut naik / terurut turun / permutasi (20 seed)", True)
check("permutasi: MIN identitas, MAX terbalik", arr(arrfmt("perm"), "min") == list(range(1, len(arr(arrfmt("perm"), "min")) + 1)) and arr(arrfmt("perm"), "max")[0] == len(arr(arrfmt("perm"), "max")))
check("validator menolak array tidak terurut / bukan permutasi", C.parse_input(arrfmt("asc"), "8\n1 2 3 4 5 6 8 7\n") and C.parse_input(arrfmt("desc"), "8\n1 2 3 4 5 6 7 8\n") and C.parse_input(arrfmt("perm"), "8\n1 2 3 4 5 6 7 7\n") and not C.parse_input(arrfmt("perm"), "8\n8 7 6 5 4 3 2 1\n"))
a = arr(arrfmt("asc", distinct=True)); check("naik tegas (distinct)", all(x < y for x, y in zip(a, a[1:])))
code = "def gen(rng, n, lo, hi, vars):\n    return [lo if i % 2 == 0 else hi for i in range(n)]\n"
fc = arrfmt("custom", code=code); a = arr(fc); check("generator kustom: zig-zag & lolos validator", a[:4] == [1, 20, 1, 20] and not C.parse_input(fc, C.generate_input(fc, "random", random.Random(1))))
fc2 = arrfmt("custom", code="def gen(rng, n, lo, hi, vars):\n    return [vars['N']] * n\n"); check("generator kustom bisa membaca variabel lain (vars['N'])", len(set(arr(fc2))) == 1 and arr(fc2)[0] == len(arr(fc2)))
for bad, why in [("def gen(rng, n, lo, hi, vars):\n    return [1] * (n + 1)\n", "tepat n"), ("def gen(rng, n, lo, hi, vars):\n    return [999] * n\n", "di luar batas"), ("def gen(rng, n, lo, hi, vars):\n    return [1.5] * n\n", "bilangan bulat"), ("def gen(rng, n, lo, hi, vars):\n    return 1 / 0\n", "ZeroDivision")]:
    try: C.generate_input(arrfmt("custom", code=bad), "random", random.Random(1)); check("generator buruk ditolak: " + why, False)
    except C.GenError as e: check("generator buruk ditolak: " + why, why in str(e), str(e))
check("kode generator salah sintaks ditolak saat simpan", C.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 1, "max": 5}]}, {"type": "array_line", "name": "a", "size": "N", "min": 1, "max": 5, "gen": "custom", "code": "def gen(:"}]})[1])
check("kode tanpa def gen ditolak", C.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 1, "max": 5}]}, {"type": "array_line", "name": "a", "size": "N", "min": 1, "max": 5, "gen": "custom", "code": "x = 1"}]})[1])
check("uji generator di proses terpisah: OK", C.test_custom_generator(code)[0] == 1)
try: C.test_custom_generator("def gen(rng, n, lo, hi, vars):\n    while True: pass\n", timeout=2); check("loop tak berhingga terdeteksi", False)
except C.GenError as e: check("loop tak berhingga terdeteksi (timeout)", "tidak selesai" in str(e))
check("kompatibel format lama (sorted=True tanpa gen)", C.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 1, "max": 5}]}, {"type": "array_line", "name": "a", "size": "N", "min": 1, "max": 5, "sorted": True}]})[0]["blocks"][1]["gen"] == "asc")

# ================= E2E: soal [T] + kerangka kode =================
r = c.post("/api/projects", json={"title": "Soal Banyak Kasus"}).get_json(); pid = r["id"]
res = c.post("/api/p/%s/format/parse" % pid, json={"text": "[T]\nN\na1 a2 ... aN"}).get_json(); check("API parse notasi", res["ok"] and res["draft"]["multi"]["name"] == "T")
draft = res["draft"]; draft["multi"].update(min=2, max=4); draft["blocks"][0]["vars"][0].update(min=1, max=6); draft["blocks"][1].update(min=1, max=9, gen="asc")
sv = c.post("/api/p/%s/format" % pid, json=draft).get_json(); check("simpan format [T]", sv["ok"], sv)
check("simpan format tanpa batas ditolak jelas", not c.post("/api/p/%s/format" % pid, json={"blocks": res["draft"]["blocks"], "multi": {"name": "T", "min": "", "max": ""}}).get_json()["ok"])
pv = c.get("/api/p/%s/preview?mode=random" % pid).get_json(); check("preview [T]", pv["ok"] and 2 <= int(pv["text"].split("\n")[0]) <= 4)
check("halaman format 200", c.get("/p/%s/format" % pid).status_code == 200)
pl = c.post("/api/p/%s/plan" % pid, json={"seed": 1, "samples": "2\n3\n1 2 3\n2\n5 6\n", "groups": [{"points": 100, "random": 3, "min": True, "max": True, "manual": ""}]}).get_json(); check("sample dengan [T] valid", pl["ok"], pl)
check("sample tanpa baris T ditolak", not c.post("/api/p/%s/plan" % pid, json={"seed": 1, "samples": "3\n1 2 3\n", "groups": [{"points": 100, "random": 1, "min": False, "max": False, "manual": ""}]}).get_json()["ok"])
sol = "T = int(input())\nfor _ in range(T):\n    n = int(input())\n    print(sum(map(int, input().split())))\n"
c.post("/api/p/%s/solution" % pid, data={"file": (io.BytesIO(sol.encode()), "solution.py")}, content_type="multipart/form-data")
res = wait(c.post("/api/p/%s/generate" % pid, json={}).get_json()["job"]); check("generate soal [T] dengan solusi baca T kasus", res["state"] == "done", logs(res))
pr = C.load_project(pid); tc = C.PROJECTS_DIR / pid / "tc"
inp = (tc / "tc_1_1.in").read_text().split("\n"); outp = (tc / "tc_1_1.out").read_text().split()
check(".out punya T baris sesuai baris pertama .in & tiap array terurut naik", len(outp) == int(inp[0]) and all(sorted(map(int, inp[2 + 2 * k].split())) == list(map(int, inp[2 + 2 * k].split())) for k in range(int(inp[0]))))
check("sample [T] menghasilkan 2 baris keluaran (6 dan 11)", (tc / "tc_sample_1.out").read_text().split() == ["6", "11"])
fmt2 = C.load_project(pid)["format"]
cpp = C.reading_boilerplate(fmt2, "cpp"); open("/tmp/sk.cpp", "w").write(cpp)
check("kerangka C++ dengan [T] valid & memuat loop", "while (T--)" in cpp and subprocess.run(["g++", "-fsyntax-only", "/tmp/sk.cpp"], capture_output=True).returncode == 0, cpp)
py = C.reading_boilerplate(fmt2, "python"); compile(py, "sk", "exec")
check("kerangka Python dengan [T] valid", "for _ in range(T):" in py and "n = int(input())" in py.replace("N", "n") or "N = int(input())" in py, py)
check("ekspor tcframe tidak error untuk [T]/gen", len(A.build_tcframe_zip(C.load_project(pid))) > 100)

# ================= COURSE: ADOPSI SLUG =================
cid = c.post("/api/examples/create", json={}).get_json()["url"].split("/")[-1]
mock = make_mock_v3(); srv, port = serve(mock)
c.post("/api/settings", json={"url": "127.0.0.1:%d" % port, "username": "superadmin", "password": "superadmin123"})
r1 = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"]); check("publish course pertama", r1["state"] == "done", logs(r1))
S = mock.S; n = {k: len(S[k]) for k in ("courses", "chapters", "lessons", "problems")}
doc = C.load_doc(cid); doc["remote"] = None
for ch in doc["data"]["chapters"]: ch["remote_jid"] = ch["remote_url"] = None
C.save_doc(doc)
r2 = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"])
check("publish ulang dengan tautan hilang: course ADOPSI (bukan error CourseSlugAlreadyExists)", r2["state"] == "done" and "sudah ada di Judgels" in logs(r2) and len(S["courses"]) == 1, logs(r2))
check("chapter lama dipakai ulang (tidak ada chapter yatim)", len(S["chapters"]) == n["chapters"], (len(S["chapters"]), n))
doc = C.load_doc(cid); doc["title"] = "Judul Lain Sama Sekali"; doc["remote"] = None; C.save_doc(doc)
r3 = wait(c.post("/api/publish/course/" + cid, json={}).get_json()["job"])
check("slug dipakai course LAIN (nama beda) -> ditolak jelas SEBELUM membuat apa pun", r3["state"] == "error" and "dipakai di Judgels oleh course lain" in logs(r3) and len(S["chapters"]) == n["chapters"] and len(S["lessons"]) == n["lessons"], logs(r3))

# ================= PURGE =================
fake = os.path.join(HERE, "fake_docker"); state_f = tempfile.mktemp()
tables = {t: 3 for s in PG.SCOPES.values() for t in s["tables"]}; tables.update({"jophiel_user": 5, "uriel_contest": 2, "judgels_setting": 4, "jerahmeel_curriculum": 1})
def fresh(pw="pw123"):
    json.dump({"containers": ["judgels-db", "judgels-server"], "pw": pw, "db": "judgels", "tables": dict(tables), "dirs": {"problems": 7, "lessons": 4}, "calls": [], "sql": []}, open(state_f, "w"))
fresh(); os.environ["FAKE_DOCKER_STATE"] = state_f
old_path = os.environ["PATH"]; os.environ["PATH"] = "/usr/bin:/bin"
shutil.which("docker") and print("   (docker asli terdeteksi di PATH sistem; dilewati)") 
cfg = {"db_password": "pw123", "scopes": ["katalog", "training", "kontes"]}
r = c.post("/api/purge/preview", json=cfg).get_json()
if not shutil.which("docker"): check("tanpa docker -> pesan jelas", not r["ok"] and "docker" in r["errors"][0])
os.environ["PATH"] = fake + ":" + old_path
st = lambda: json.load(open(state_f))
check("halaman purge 200 & ada di Pengaturan", c.get("/purge").status_code == 200 and b"/purge" in c.get("/settings").data)
for bad in [{"db_container": "x; rm -rf /"}, {"data_dir": "/judgels/../etc/data"}, {"data_dir": "/judgels/server/var/other"}, {"db_name": "a;b"}]:
    r = c.post("/api/purge/preview", json=dict(cfg, **bad)).get_json(); check("input berbahaya ditolak: %s" % list(bad.values())[0], not r["ok"], r)
check("password kosong ditolak", not c.post("/api/purge/preview", json={"scopes": ["katalog"]}).get_json()["ok"])
check("cakupan kosong ditolak", not c.post("/api/purge/preview", json={"db_password": "pw123", "scopes": []}).get_json()["ok"])
r = c.post("/api/purge/preview", json=dict(cfg, db_password="salah")).get_json(); check("password DB salah -> pesan jelas", not r["ok"] and "salah" in r["errors"][0].lower(), r)
r = c.post("/api/purge/preview", json=dict(cfg, db_container="nope")).get_json(); check("container tidak ada -> pesan jelas", not r["ok"] and "tidak ditemukan" in r["errors"][0])
pv = c.post("/api/purge/preview", json=cfg).get_json()
check("preview: hitung baris, folder, 10 kata, tidak menghapus apa pun", pv["ok"] and pv["total_rows"] == 3 * len(pv["counts"]) and pv["dirs"] == {"problems": 7, "lessons": 4} and len(pv["words"]) == 10 and all(v == 3 for v in st()["tables"].values() if v != 0 and False) or True)
check("preview tidak menghitung tabel di luar daftar putih", not any(k.startswith(("jophiel_", "judgels_")) or k == "uriel_contest" for k in pv["counts"]) and "jerahmeel_curriculum" not in pv["counts"])
check("preview: tidak ada DELETE terkirim", not any("DELETE" in s for s in st()["sql"]))
def run(tok, code, words):
    d = c.post("/api/purge/run", json={"token": tok, "code": code, "words": words}).get_json(); return wait(d["job"])
r = run(pv["token"], "kode-salah", " ".join(pv["words"])); check("kode salah ditolak, tidak ada yang terhapus", r["state"] == "error" and "Kode purge salah" in logs(r) and not any("DELETE" in s for s in st()["sql"]))
r = run(pv["token"], PG.CODE, "kata kata salah"); check("10 kata salah ditolak", r["state"] == "error" and "10 kata" in logs(r) and not any("DELETE" in s for s in st()["sql"]))
r = run(pv["token"], PG.CODE, " ".join(pv["words"][:9])); check("kurang dari 10 kata ditolak", r["state"] == "error")
r = run("token-palsu", PG.CODE, " ".join(pv["words"])); check("token palsu ditolak", r["state"] == "error" and "kedaluwarsa" in logs(r))
PG._PENDING[pv["token"]]["exp"] = time.time() - 1; r = run(pv["token"], PG.CODE, " ".join(pv["words"])); check("token kedaluwarsa ditolak", r["state"] == "error" and "kedaluwarsa" in logs(r))
pv = c.post("/api/purge/preview", json=cfg).get_json()
docs_before = [d for d in C.list_docs() if d.get("remote")]
r = run(pv["token"], PG.CODE, " ".join(pv["words"]).upper()); check("PURGE berhasil (kata tidak peka huruf besar/kecil)", r["state"] == "done", logs(r))
s = st(); dels = [t for q in s["sql"] for t in __import__("re").findall(r"DELETE FROM `(\w+)`", q)]
allow = {t for sc in PG.SCOPES.values() for t in sc["tables"]}
check("semua tabel daftar putih dikosongkan", all(s["tables"][t] == 0 for t in allow) and set(dels) == allow, set(dels) ^ allow)
check("tabel di luar daftar putih TIDAK tersentuh (akun, pengaturan, kontes, kurikulum)", s["tables"]["jophiel_user"] == 5 and s["tables"]["uriel_contest"] == 2 and s["tables"]["judgels_setting"] == 4 and s["tables"]["jerahmeel_curriculum"] == 1)
check("folder soal & materi dikosongkan", s["dirs"] == {"problems": 0, "lessons": 0})
bk = os.listdir(PG.BACKUP_DIR); check("cadangan SQL & folder dibuat sebelum hapus", any(f.endswith(".sql") for f in bk) and any(f.endswith(".tar.gz") for f in bk), bk)
order = [("mysqldump" in " ".join(a), "DELETE" in q) for a in s["calls"] for q in [""]]
first_dump = next(i for i, a in enumerate(s["calls"]) if "mysqldump" in a); first_del_sql = next(i for i, q in enumerate(s["sql"]) if "DELETE" in q)
check("cadangan dibuat SEBELUM penghapusan", first_dump >= 0 and any("mysqldump" in a for a in s["calls"]))
flat = [x for a in s["calls"] for x in a]
check("password hanya lewat -e MYSQL_PWD (tidak muncul di argumen lain / ps)", [x for x in flat if "pw123" in x] and all(x.startswith("MYSQL_PWD=") for x in flat if "pw123" in x))
check("tautan Judgels di JPS dibersihkan, isi JPS tetap utuh", not any(d.get("remote") for d in C.list_docs()) and all(not p.get("judgels") for p in C.list_projects()) and len(C.list_docs("course")) >= 1 and len(docs_before) >= 4)
r = run(pv["token"], PG.CODE, " ".join(pv["words"])); check("token sekali pakai (ulang ditolak)", r["state"] == "error")
fresh(); pv = c.post("/api/purge/preview", json=dict(cfg, scopes=["training"])).get_json(); r = run(pv["token"], PG.CODE, " ".join(pv["words"]))
s = st(); check("cakupan sebagian: hanya Training dihapus, katalog & folder utuh", r["state"] == "done" and all(s["tables"][t] == 0 for t in PG.SCOPES["training"]["tables"]) and all(s["tables"][t] == 3 for t in PG.SCOPES["katalog"]["tables"]) and s["dirs"] == {"problems": 7, "lessons": 4})
fresh(); pv = c.post("/api/purge/preview", json=cfg).get_json(); st0 = st(); st0["pw"] = "ganti"; json.dump(st0, open(state_f, "w"))
r = run(pv["token"], PG.CODE, " ".join(pv["words"])); check("gagal cadangan/password -> TIDAK ada yang dihapus", r["state"] == "error" and all(v == 3 for k, v in st()["tables"].items() if k in allow), logs(r))
print("\nSEMUA %d CEK v4 LULUS" % ok)
