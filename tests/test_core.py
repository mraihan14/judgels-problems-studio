import os, sys, random, json, tempfile, shutil
os.environ["STUDIO_WORKSPACE"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio_core as A
from pathlib import Path

ok = 0
def check(name, cond, extra=""):
    global ok
    if not cond:
        print("FAIL:", name, extra); sys.exit(1)
    ok += 1; print("  ok -", name)

# ---------- ID ----------
import datetime as dt
t = dt.datetime(2026, 12, 8, 10, 30, 5, 123456)
s1, j1 = A.make_ids("Menentukan Diskon!", t)
s2, j2 = A.make_ids("Menentukan Diskon!", t)
check("slug = judul + timestamp", s1 == "menentukan-diskon-20261208103005", s1)
check("slug lolos regex Judgels", A.SLUG_RE.match(s1) is not None)
check("local jid unik walau judul+waktu sama (nonce)", j1 != j2)
check("local jid format", A.PID_RE.match(j1) is not None, j1)
s3, _ = A.make_ids("Menentukan Diskon!", t, taken_slugs={s1})
check("slug bentrok lokal -> sufiks acak", s3 != s1 and A.SLUG_RE.match(s3))
long_s, _ = A.make_ids("x" * 300, t)
check("judul panjang tetap <=75", len(long_s) <= 75, len(long_s))
check("judul non-ascii/kosong -> fallback", A.make_ids("###", t)[0].startswith("soal-"))

# ---------- format ----------
fmt, e = A.normalize_format(A.default_format()); check("default format valid", not e, e)
_, e = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 5, "max": 1}]}]}); check("min>max ditolak", e)
_, e = A.normalize_format({"blocks": [{"type": "array_line", "name": "A", "size": "N", "min": 1, "max": 5}]}); check("size var belum didefinisikan ditolak", e)
_, e = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 1, "max": 5}, {"name": "N", "min": 1, "max": 5}]}]}); check("nama kembar ditolak", e)
_, e = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "1x", "min": 1, "max": 5}]}]}); check("nama tidak valid ditolak", e)
_, e = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": "abc", "max": 5}]}]}); check("min non-angka ditolak", e)
_, e = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 0, "max": 5}]}, {"type": "array_line", "name": "A", "size": "N", "min": 1, "max": 5}]}); check("size var min<1 ditolak", e)
_, e = A.normalize_format({"blocks": []}); check("format kosong ditolak", e)
f2, e = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": "1", "max": "1000000000000"}]}]}); check("angka besar (string) -> int", not e and f2["blocks"][0]["vars"][0]["max"] == 10**12)

# ---------- generator ----------
big = {"blocks": [
    {"type": "line", "vars": [{"name": "N", "min": 1, "max": 20}, {"name": "M", "min": 2, "max": 6}]},
    {"type": "array_line", "name": "A", "size": "N", "min": -5, "max": 50, "sorted": True, "distinct": True},
    {"type": "array_lines", "name": "B", "size": "N", "min": 1, "max": 9, "sorted": False, "distinct": False},
    {"type": "matrix", "name": "G", "rows": "N", "cols": "M", "min": 0, "max": 9},
    {"type": "string_line", "name": "S", "size": "M", "charset": "lower", "custom": ""},
    {"type": "string_line", "name": "T", "size": "3", "charset": "custom", "custom": "xyz"}]}
bf, e = A.normalize_format(big); check("format kompleks valid", not e, e)
for mode in ("min", "max", "random"):
    for seed in range(40):
        txt = A.generate_input(bf, mode, random.Random(seed))
        errs = A.parse_input(bf, txt)
        if errs: check("generator+validator sepakat (%s,%d)" % (mode, seed), False, errs + [txt])
check("generator selalu lolos validator (3 mode x 40 seed)", True)
lines = A.generate_input(bf, "min", random.Random(1)).split("\n")
check("mode min: N=1 M=2", lines[0] == "1 2", lines[0])
lines = A.generate_input(bf, "max", random.Random(1)).split("\n")
check("mode max: N=20 M=6", lines[0] == "20 6", lines[0])
a1 = A.generate_input(bf, "random", random.Random("s|tc_1_3")); a2 = A.generate_input(bf, "random", random.Random("s|tc_1_3"))
check("deterministik untuk seed sama", a1 == a2)
txt = A.generate_input(bf, "random", random.Random(3))
arr = list(map(int, txt.split("\n")[1].split()))
check("array sorted & distinct", arr == sorted(arr) and len(set(arr)) == len(arr))
# override subtask
ov_txt = A.generate_input(bf, "max", random.Random(1), {"N": 5})
check("override N<=5 dipatuhi", ov_txt.split("\n")[0].startswith("5 "))
check("validator menolak N di atas override", A.parse_input(bf, A.generate_input(bf, "max", random.Random(1)), {"N": 5}))
# distinct tidak mungkin
imp, _ = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 10, "max": 10}]}, {"type": "array_line", "name": "A", "size": "N", "min": 1, "max": 3, "sorted": False, "distinct": True}]})
try: A.generate_input(imp, "random", random.Random(1)); check("distinct mustahil -> GenError", False)
except A.GenError: check("distinct mustahil -> GenError", True)
huge, _ = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 10**7, "max": 10**7}]}, {"type": "array_line", "name": "A", "size": "N", "min": 1, "max": 3, "sorted": False, "distinct": False}]})
try: A.generate_input(huge, "random", random.Random(1)); check("batas ukuran test case", False)
except A.GenError: check("batas ukuran test case (pengaman)", True)

# ---------- validator (sample salah) ----------
d = A.default_format(); df, _ = A.normalize_format(d)
check("sample valid lolos", A.parse_input(df, "2\n3 4\n") == [])
check("sample: jumlah elemen kurang", A.parse_input(df, "3\n3 4\n"))
check("sample: di luar batas", A.parse_input(df, "2\n3 99999999\n"))
check("sample: bukan angka", A.parse_input(df, "2\n3 x\n"))
check("sample: baris berlebih", A.parse_input(df, "2\n3 4\n5\n"))
check("sample: dua spasi ditolak", A.parse_input(df, "2\n3  4\n"))
check("sample: CRLF diterima", A.parse_input(df, "2\r\n3 4\r\n") == [])
check("sample: kosong", A.parse_input(df, ""))
sf, _ = A.normalize_format({"blocks": [{"type": "line", "vars": [{"name": "N", "min": 1, "max": 5}]}, {"type": "string_line", "name": "S", "size": "N", "charset": "lower", "custom": ""}]})
check("string: huruf besar ditolak", A.parse_input(sf, "3\nabC\n"))
check("string: panjang salah ditolak", A.parse_input(sf, "3\nab\n"))
check("string valid", A.parse_input(sf, "3\nabc\n") == [])

# ---------- rencana ----------
plan, e = A.normalize_plan(A.default_plan("BatchWithSubtasks"), df, "BatchWithSubtasks"); check("default plan subtask valid", not e, e)
plan, e = A.normalize_plan(A.default_plan("Batch"), df, "Batch"); check("default plan batch valid", not e, e)
bad = A.default_plan("BatchWithSubtasks"); bad["groups"][0]["overrides"] = {"A": 5}; bad["groups"][1]["overrides"] = {"A": 3}
_, e = A.normalize_plan(bad, df, "BatchWithSubtasks"); check("subtask makin ketat ditolak", e and "KETAT" in e[0], e)
bad = A.default_plan("BatchWithSubtasks"); bad["groups"][0]["overrides"] = {"A": 99999999999}
_, e = A.normalize_plan(bad, df, "BatchWithSubtasks"); check("override melebihi batas global ditolak", e)
bad = A.default_plan("BatchWithSubtasks"); bad["groups"][0]["overrides"] = {"ZZ": 5}
_, e = A.normalize_plan(bad, df, "BatchWithSubtasks"); check("override variabel tak dikenal ditolak", e)
bad = A.default_plan("Batch"); bad["samples"] = ["2\n3\n"]
_, e = A.normalize_plan(bad, df, "Batch"); check("sample tak sesuai format ditolak", e and "Sample 1" in e[0], e)
bad = A.default_plan("Batch"); bad["groups"][0].update(random=0, min=False, max=False, manual=[])
_, e = A.normalize_plan(bad, df, "Batch"); check("grup tanpa kasus ditolak", e)
bad = A.default_plan("Batch"); bad["groups"][0]["manual"] = "1\n5\n---\n3\n1 2 3"
p3, e = A.normalize_plan(bad, df, "Batch"); check("kasus manual dipisah '---' & divalidasi", not e and len(p3["groups"][0]["manual"]) == 2, e)
bad = A.default_plan("Batch"); bad["groups"][0]["random"] = 500
_, e = A.normalize_plan(bad, df, "Batch"); check("random > 200 ditolak", e)

# ---------- build_cases + grading_config ----------
proj = {"id": "JIDLOCALx", "engine": "BatchWithSubtasks", "plan": A.normalize_plan(A.default_plan("BatchWithSubtasks"), df, "BatchWithSubtasks")[0],
        "time_limit_ms": 2000, "memory_limit_kb": 262144}
cs = A.build_cases(proj)
names = [c["name"] for c in cs]
check("penamaan tcframe tc_<g>_<n> & tc_sample_<n>", names[0] == "tc_sample_1" and "tc_1_1" in names and "tc_2_1" in names, names)
check("jumlah kasus sesuai rencana", len(cs) == 1 + (1 + 0 + 3) + (1 + 1 + 4), len(cs))
tmp = Path(os.environ["STUDIO_WORKSPACE"]) / "projects" / "JIDLOCALx" / "tc"; tmp.mkdir(parents=True)
for c in cs: (tmp / (c["name"] + ".in")).write_text("x"); (tmp / (c["name"] + ".out")).write_text("y")
proj["generated"] = {"cases": [{"name": c["name"], "group": c["group"], "kind": c["kind"], "status": "OK"} for c in cs]}
cfg = A.grading_config(proj)
check("config subtask: subtaskPoints", cfg["subtaskPoints"] == [50, 50], cfg["subtaskPoints"])
tg = {g["id"]: g for g in cfg["testData"]}
check("config: sample group id 0 -> subtaskIds [0]", all(t["subtaskIds"] == [0] for t in tg[0]["testCases"]))
check("config: grup 1 -> subtask [1,2]", all(t["subtaskIds"] == [1, 2] for t in tg[1]["testCases"]))
check("config: grup 2 -> subtask [2]", all(t["subtaskIds"] == [2] for t in tg[2]["testCases"]))
proj["engine"] = "Batch"; proj["plan"] = A.normalize_plan(A.default_plan("Batch"), df, "Batch")[0]
cs = A.build_cases(proj); proj["generated"] = {"cases": [{"name": c["name"], "group": c["group"], "kind": c["kind"], "status": "OK"} for c in cs]}
for c in cs: (tmp / (c["name"] + ".in")).write_text("x"); (tmp / (c["name"] + ".out")).write_text("y")
cfg = A.grading_config(proj)
check("config batch: grup 0 & -1 (sama dgn config.json aslinya)", [g["id"] for g in cfg["testData"]] == [0, -1] and "subtaskPoints" not in cfg)
check("config batch: subtaskIds [-1]", all(t["subtaskIds"] == [-1] for t in cfg["testData"][1]["testCases"]))

print("\nSEMUA %d CEK LOGIKA INTI LULUS" % ok)
