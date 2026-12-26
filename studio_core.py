#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Judgels Problem Studio
======================
Satu file Python (Flask) untuk membuat soal di LUAR Judgels, lalu mengimpornya ke Judgels.

  1. Pilih PDF sebagai soal
  2. ID unik otomatis (slug = judul + waktu sekarang)
  3. Generate test case ala tcframe (format input lewat GUI)
  4. Upload solusi (cpp / c / java / py) -> .out dibuat otomatis
  5. Tampilan mengikuti Judgels/TLX
  6. Impor ke Judgels lewat REST API resmi (/api/v4/problems/...)

Jalankan:  python3 app.py      lalu buka  http://localhost:5050
Detail lengkap ada di README.md
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import zipfile
from pathlib import Path

import requests
from flask import abort

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE = Path(os.environ.get("STUDIO_WORKSPACE", BASE_DIR / "workspace"))
PROJECTS_DIR = WORKSPACE / "projects"
SETTINGS_FILE = WORKSPACE / "settings.json"
DOCS_DIR = WORKSPACE / "docs"
MEDIA_DIR = WORKSPACE / "media"

PID_RE = re.compile(r"^JIDLOCAL[A-Za-z0-9]{19}$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SLUG_RE = re.compile(r"^[a-zA-Z0-9-]{3,75}$")  # sama dengan validasi Slug di judgels-client
CASE_NAME = "tc"  # nama dasar file test case: tc_<grup>_<no>.in  (format tcframe)
MAX_TOKENS = 3_000_000  # batas pengaman jumlah angka per test case
RUN_TIMEOUT = int(os.environ.get("STUDIO_RUN_TIMEOUT", 20))  # detik, batas menjalankan solusi saat membuat .out

LANGS = {"id-ID": "Bahasa Indonesia", "en-US": "English"}
ENGINES = {
    "Batch": "Tanpa subtask (Batch)",
    "BatchWithSubtasks": "Dengan subtask (Batch with Subtasks)",
}
GENS = {"random": "Acak", "asc": "Terurut naik", "desc": "Terurut turun", "perm": "Permutasi 1..n", "custom": "Generator kustom (kode Python)"}
CHARSETS = {
    "lower": "abcdefghijklmnopqrstuvwxyz",
    "upper": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "digits": "0123456789",
    "alnum": "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
}

_lock = threading.RLock()


# ----------------------------------------------------------------------------
# Util umum
# ----------------------------------------------------------------------------
def now_iso():
    return dt.datetime.now().isoformat()


def slugify(title):
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:50].strip("-") or "soal"


_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _b62(n):
    out = ""
    while n:
        n, r = divmod(n, 62)
        out = _B62[r] + out
    return out or "0"


def make_ids(title, when=None, taken_slugs=()):
    """ID unik dari judul + waktu sekarang.

    - slug      : judul-yang-di-slug + YYYYMMDDHHMMSS  -> inilah pengenal unik di Judgels
                  (server Judgels membuat JID aslinya sendiri; JID tidak bisa dititipkan lewat API)
    - local_jid : 'JIDLOCAL' + 19 karakter hash(judul | waktu mikrodetik | nonce acak)
    """
    when = when or dt.datetime.now()
    ts = when.strftime("%Y%m%d%H%M%S")
    slug = "%s-%s" % (slugify(title), ts)
    while slug in taken_slugs:  # judul sama di detik yang sama
        slug = "%s-%s-%s" % (slugify(title), ts, secrets.token_hex(2))
    seed = "%s|%s|%s" % (title, when.isoformat(), secrets.token_hex(8))
    digest = int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16)
    local_jid = "JIDLOCAL" + _b62(digest).rjust(19, "0")[:19]
    assert SLUG_RE.match(slug), slug
    return slug, local_jid


# ----------------------------------------------------------------------------
# Penyimpanan proyek (folder per proyek, project.json)
# ----------------------------------------------------------------------------
def proj_dir(pid):
    if not PID_RE.match(pid or ""):
        abort(404)
    return PROJECTS_DIR / pid


def load_project(pid):
    f = proj_dir(pid) / "project.json"
    if not f.exists():
        abort(404)
    with _lock:
        return json.loads(f.read_text("utf-8"))


def save_project(p, touch=True):
    if touch:
        p["updated_at"] = now_iso()
    d = PROJECTS_DIR / p["id"]
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "project.json.tmp"
    with _lock:
        tmp.write_text(json.dumps(p, indent=2, ensure_ascii=False), "utf-8")
        os.replace(tmp, d / "project.json")


def list_projects():
    out = []
    if PROJECTS_DIR.exists():
        for d in PROJECTS_DIR.iterdir():
            f = d / "project.json"
            if f.exists():
                try:
                    out.append(json.loads(f.read_text("utf-8")))
                except ValueError:
                    pass
    out.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    return out


def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {"url": os.environ.get("JUDGELS_URL", "http://localhost"),
                "username": os.environ.get("JUDGELS_USER", "superadmin")}


def save_settings(s):
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, indent=2), "utf-8")


# ----------------------------------------------------------------------------
# Model format input (padanan segmen tcframe)
#   line        -> LINE(A, B)
#   array_line  -> LINE(A % SIZE(N))
#   array_lines -> LINES(A) % SIZE(N)
#   matrix      -> GRID(G) % SIZE(R, C)
#   string_line -> LINE(S)
# ----------------------------------------------------------------------------
def default_format():
    return {"blocks": [
        {"type": "line", "vars": [{"name": "N", "min": 1, "max": 1000}]},
        {"type": "array_line", "name": "A", "size": "N", "min": 1, "max": 1000000,
         "sorted": False, "distinct": False},
    ]}


def _to_int(v, label, errors):
    try:
        if isinstance(v, bool):
            raise ValueError
        if isinstance(v, float) and v != int(v):
            raise ValueError
        return int(str(v).strip()) if not isinstance(v, int) else v
    except (ValueError, TypeError):
        errors.append("%s harus bilangan bulat (diisi: %r)" % (label, v))
        return None


def normalize_format(raw):
    """Bersihkan + validasi format dari GUI. Return (format, [pesan error])."""
    errors = []
    blocks_in = (raw or {}).get("blocks") or []
    if not blocks_in:
        return {"blocks": []}, ["Format input masih kosong: tambahkan minimal satu blok."]
    names, scalars, blocks, multi = set(), {}, [], None

    def new_name(n, where):
        n = (n or "").strip()
        if not NAME_RE.match(n):
            errors.append("%s: nama variabel %r tidak valid (huruf/angka/underscore, tidak boleh diawali angka)" % (where, n))
        elif n in names:
            errors.append("%s: nama variabel %r dipakai dua kali" % (where, n))
        names.add(n)
        return n

    def check_size(s, where, allow_int=True):
        s = str(s).strip()
        if re.fullmatch(r"\d+", s):
            if int(s) < 1:
                errors.append("%s: ukuran konstanta harus >= 1" % where)
            return s
        if s in scalars:
            if scalars[s]["min"] < 1:
                errors.append("%s: variabel ukuran %s harus punya min >= 1" % (where, s))
            return s
        errors.append("%s: ukuran %r harus angka atau variabel skalar yang SUDAH didefinisikan di atasnya" % (where, s))
        return s

    mraw = (raw or {}).get("multi")
    if mraw and str(mraw.get("name") or "").strip():
        mn = new_name(mraw.get("name"), "Banyak test case")
        mlo = _to_int(mraw.get("min"), "Banyak test case %s.min" % mn, errors)
        mhi = _to_int(mraw.get("max"), "Banyak test case %s.max" % mn, errors)
        if mlo is not None and mhi is not None:
            if mlo < 1 or mlo > mhi:
                errors.append("Banyak test case %s: butuh 1 <= min <= max (diisi %d..%d)" % (mn, mlo, mhi))
            if mhi > 100000:
                errors.append("Banyak test case %s: max terlalu besar (batas 100000)" % mn)
        multi = {"name": mn, "min": mlo, "max": mhi}
    for i, b in enumerate(blocks_in, 1):
        where = "Blok %d" % i
        t = b.get("type")
        if t == "line":
            vs = []
            if not b.get("vars"):
                errors.append("%s: baris kosong, isi minimal satu variabel" % where)
            for v in b.get("vars", []):
                name = new_name(v.get("name"), where)
                lo = _to_int(v.get("min"), "%s %s.min" % (where, name), errors)
                hi = _to_int(v.get("max"), "%s %s.max" % (where, name), errors)
                if lo is not None and hi is not None:
                    if lo > hi:
                        errors.append("%s: %s min (%d) > max (%d)" % (where, name, lo, hi))
                    scalars[name] = {"min": lo, "max": hi}
                vs.append({"name": name, "min": lo, "max": hi})
            blocks.append({"type": "line", "vars": vs})
        elif t in ("array_line", "array_lines"):
            name = new_name(b.get("name"), where)
            size = check_size(b.get("size", ""), "%s (%s)" % (where, name))
            gen = b.get("gen") or ("asc" if b.get("sorted") else "random")
            if gen not in GENS:
                errors.append("%s: mode array %r tidak dikenal" % (where, gen))
                gen = "random"
            if gen == "perm":  # permutasi selalu berisi 1..n, rentang tidak dipakai
                lo, hi = 1, 10 ** 9
            else:
                lo = _to_int(b.get("min"), "%s %s.min" % (where, name), errors)
                hi = _to_int(b.get("max"), "%s %s.max" % (where, name), errors)
            if lo is not None and hi is not None and lo > hi:
                errors.append("%s: %s min (%d) > max (%d)" % (where, name, lo, hi))
            code = str(b.get("code") or "")
            if gen == "custom":
                if "def gen" not in code:
                    errors.append("%s: kode generator %s harus mendefinisikan  def gen(rng, n, lo, hi, vars)" % (where, name))
                else:
                    try:
                        compile(code, "<generator>", "exec")
                    except SyntaxError as e:
                        errors.append("%s: kode generator %s salah sintaks (baris %s): %s" % (where, name, e.lineno, e.msg))
            blocks.append({"type": t, "name": name, "size": size, "min": lo, "max": hi, "gen": gen,
                           "code": code if gen == "custom" else "", "sorted": gen == "asc",
                           "distinct": bool(b.get("distinct")) or gen == "perm"})
        elif t == "matrix":
            name = new_name(b.get("name"), where)
            rows = check_size(b.get("rows", ""), "%s (%s) baris" % (where, name))
            cols = check_size(b.get("cols", ""), "%s (%s) kolom" % (where, name))
            lo = _to_int(b.get("min"), "%s %s.min" % (where, name), errors)
            hi = _to_int(b.get("max"), "%s %s.max" % (where, name), errors)
            if lo is not None and hi is not None and lo > hi:
                errors.append("%s: %s min (%d) > max (%d)" % (where, name, lo, hi))
            blocks.append({"type": "matrix", "name": name, "rows": rows, "cols": cols, "min": lo, "max": hi})
        elif t == "string_line":
            name = new_name(b.get("name"), where)
            size = check_size(b.get("size", ""), "%s (%s)" % (where, name))
            cs = b.get("charset", "lower")
            custom = str(b.get("custom", ""))
            if cs not in CHARSETS and cs != "custom":
                errors.append("%s: charset %r tidak dikenal" % (where, cs))
            if cs == "custom" and (not custom or re.search(r"\s", custom)):
                errors.append("%s: charset kustom tidak boleh kosong/berisi spasi" % where)
            blocks.append({"type": "string_line", "name": name, "size": size, "charset": cs, "custom": custom})
        else:
            errors.append("%s: tipe %r tidak dikenal" % (where, t))
    out = {"blocks": blocks}
    if multi:
        out["multi"] = multi
    return out, errors


def format_vars(fmt):
    """Daftar variabel yang punya rentang angka (untuk override subtask): [(nama, min, max, jenis)]"""
    out = []
    if fmt.get("multi"):
        out.append((fmt["multi"]["name"], fmt["multi"]["min"], fmt["multi"]["max"], "jumlah test case"))
    for b in fmt["blocks"]:
        if b["type"] == "line":
            for v in b["vars"]:
                out.append((v["name"], v["min"], v["max"], "skalar"))
        elif b["type"] in ("array_line", "array_lines"):
            out.append((b["name"], b["min"], b["max"], "elemen array"))
        elif b["type"] == "matrix":
            out.append((b["name"], b["min"], b["max"], "elemen matriks"))
    return out


# ----------------------------------------------------------------------------
# Generator acak (padanan rnd di tcframe)
# ----------------------------------------------------------------------------
class GenError(Exception):
    pass


def _charset(b):
    return b["custom"] if b["charset"] == "custom" else CHARSETS[b["charset"]]


_CUSTOM = {}


def _custom_fn(code):
    key = hashlib.sha1(code.encode("utf-8")).hexdigest()
    if key not in _CUSTOM:
        ns = {"__name__": "jps_generator"}
        try:
            exec(compile(code, "<generator>", "exec"), ns)  # kode milikmu sendiri, dijalankan lokal seperti solusi
        except Exception as e:  # noqa: BLE001
            raise GenError("Kode generator tidak bisa dimuat: %s" % e)
        if not callable(ns.get("gen")):
            raise GenError("Kode generator harus mendefinisikan  def gen(rng, n, lo, hi, vars)")
        _CUSTOM[key] = ns["gen"]
    return _CUSTOM[key]


def run_custom_generator(code, rng, n, lo, hi, values, mode):
    fn = _custom_fn(code)
    try:
        res = fn(rng, n, lo, hi, dict(values, _mode=mode))
        res = list(res)
    except GenError:
        raise
    except Exception as e:  # noqa: BLE001
        raise GenError("Generator kustom error: %s: %s" % (type(e).__name__, e))
    if len(res) != n:
        raise GenError("Generator kustom harus mengembalikan tepat n=%d angka (dapat %d)" % (n, len(res)))
    for x in res:
        if isinstance(x, bool) or not isinstance(x, int):
            raise GenError("Generator kustom harus mengembalikan bilangan bulat (dapat %r)" % (x,))
        if x < lo or x > hi:
            raise GenError("Generator kustom menghasilkan %d di luar batas %d..%d" % (x, lo, hi))
    return res


def test_custom_generator(code, timeout=8):
    """Uji kode generator di proses terpisah (menangkap loop tak berhingga) sebelum dipakai."""
    prog = ("import sys, json, random\ncode = json.load(sys.stdin)\nns = {}\nexec(compile(code, '<generator>', 'exec'), ns)\n"
            "r = ns['gen'](random.Random(1), 8, 1, 100, {'N': 8, '_mode': 'random'})\nprint(json.dumps(list(r)))")
    try:
        r = subprocess.run([sys.executable, "-c", prog], input=json.dumps(code), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GenError("Generator tidak selesai dalam %d detik (loop tak berhingga?)" % timeout)
    if r.returncode:
        raise GenError("Generator error: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    return json.loads(r.stdout)


def generate_input(fmt, mode, rng, overrides=None):
    """Buat satu input. mode: 'random' | 'min' | 'max'. overrides: {nama: max_baru}.
    Bila format punya [T] (multi), keluaran = baris T lalu T kasus dengan nilai acak masing-masing."""
    overrides = overrides or {}
    lines, tokens = [], [0]

    def rng_range(name, lo, hi):
        hi = min(hi, overrides[name]) if name in overrides else hi
        if hi < lo:
            raise GenError("Rentang %s kosong (min %d > max %d setelah override subtask)" % (name, lo, hi))
        return lo, hi

    def pick(lo, hi):
        return lo if mode == "min" else hi if mode == "max" else rng.randint(lo, hi)

    def budget(n):
        tokens[0] += n
        if tokens[0] > MAX_TOKENS:
            raise GenError("Test case terlalu besar (> %d angka). Kecilkan batas atas N atau jumlah kasus." % MAX_TOKENS)

    def one_case():
        values = {}

        def size_of(s):
            return int(s) if re.fullmatch(r"\d+", s) else values[s]

        for b in fmt["blocks"]:
            t = b["type"]
            if t == "line":
                row = []
                for v in b["vars"]:
                    lo, hi = rng_range(v["name"], v["min"], v["max"])
                    values[v["name"]] = pick(lo, hi)
                    row.append(str(values[v["name"]]))
                lines.append(" ".join(row))
            elif t in ("array_line", "array_lines"):
                n = size_of(b["size"])
                budget(n)
                gen = b.get("gen") or ("asc" if b.get("sorted") else "random")
                if gen == "perm":
                    arr = list(range(1, n + 1))
                    if mode == "max":
                        arr.reverse()
                    elif mode == "random":
                        rng.shuffle(arr)
                elif gen == "custom":
                    lo, hi = rng_range(b["name"], b["min"], b["max"])
                    arr = run_custom_generator(b["code"], rng, n, lo, hi, values, mode)
                else:
                    lo, hi = rng_range(b["name"], b["min"], b["max"])
                    span = hi - lo + 1
                    if b["distinct"] and n > span:
                        raise GenError("%s: butuh %d nilai berbeda tapi rentang %d..%d hanya berisi %d" % (b["name"], n, lo, hi, span))
                    if b["distinct"]:
                        if mode == "min":
                            arr = list(range(lo, lo + n))
                        elif mode == "max":
                            arr = list(range(hi - n + 1, hi + 1))
                        elif span <= 5_000_000:
                            arr = rng.sample(range(lo, hi + 1), n)
                        else:
                            seen = set()
                            while len(seen) < n:
                                seen.add(rng.randint(lo, hi))
                            arr = list(seen)
                            rng.shuffle(arr)
                    else:
                        arr = [pick(lo, hi) for _ in range(n)]
                    if gen == "asc":
                        arr.sort()
                    elif gen == "desc":
                        arr.sort(reverse=True)
                values[b["name"]] = arr
                if t == "array_line":
                    lines.append(" ".join(map(str, arr)))
                else:
                    lines.extend(map(str, arr))
            elif t == "matrix":
                r, c = size_of(b["rows"]), size_of(b["cols"])
                budget(r * c)
                lo, hi = rng_range(b["name"], b["min"], b["max"])
                m = [[pick(lo, hi) for _ in range(c)] for _ in range(r)]
                values[b["name"]] = m
                lines.extend(" ".join(map(str, row)) for row in m)
            elif t == "string_line":
                n = size_of(b["size"])
                budget(n)
                cs = _charset(b)
                s = cs[0] * n if mode == "min" else cs[-1] * n if mode == "max" else "".join(rng.choice(cs) for _ in range(n))
                values[b["name"]] = s
                lines.append(s)

    multi = fmt.get("multi")
    reps = 1
    if multi:
        lo, hi = rng_range(multi["name"], multi["min"], multi["max"])
        reps = pick(lo, hi)
        lines.append(str(reps))
    for _ in range(reps):
        one_case()
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------
# Validator (padanan "sample harus sesuai InputFormat" + CONS di tcframe)
# ----------------------------------------------------------------------------
def parse_input(fmt, text, overrides=None):
    """Cek teks input terhadap format + batas. Return list pesan error ([] = valid)."""
    overrides = overrides or {}
    errs = []
    raw = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = raw.split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    pos = 0
    values = {}

    def hi_of(name, hi):
        return min(hi, overrides[name]) if name in overrides else hi

    def take():
        nonlocal pos
        if pos >= len(lines):
            return None
        pos += 1
        return lines[pos - 1]

    def ints(line, count, ln, label):
        toks = line.split(" ") if line != "" else []
        if len(toks) != count or any(t == "" for t in toks):
            errs.append("Baris %d (%s): butuh tepat %d angka dipisah satu spasi, ditemukan %d token" % (ln, label, count, len(toks)))
            return None
        out = []
        for t in toks:
            if not re.fullmatch(r"-?\d+", t):
                errs.append("Baris %d (%s): %r bukan bilangan bulat" % (ln, label, t))
                return None
            out.append(int(t))
        return out

    def size_of(s):
        return int(s) if re.fullmatch(r"\d+", s) else values.get(s, 0)

    def one_case():
        values.clear()
        for b in fmt["blocks"]:
            if errs:
                return
            t = b["type"]
            if t == "line":
                line = take()
                if line is None:
                    errs.append("Input berakhir terlalu cepat: baris untuk %s tidak ada" % ", ".join(v["name"] for v in b["vars"]))
                    return
                row = ints(line, len(b["vars"]), pos, ", ".join(v["name"] for v in b["vars"]))
                if row is not None:
                    for v, x in zip(b["vars"], row):
                        values[v["name"]] = x
                        hi = hi_of(v["name"], v["max"])
                        if not (v["min"] <= x <= hi):
                            errs.append("Baris %d: %s = %d di luar batas %d..%d" % (pos, v["name"], x, v["min"], hi))
            elif t in ("array_line", "array_lines", "matrix"):
                if t == "matrix":
                    rows_needed, per = size_of(b["rows"]), size_of(b["cols"])
                elif t == "array_line":
                    rows_needed, per = 1, size_of(b["size"])
                else:
                    rows_needed, per = size_of(b["size"]), 1
                gen = b.get("gen") or ("asc" if b.get("sorted") else "random")
                hi = hi_of(b["name"], b["max"])
                flat = []
                for _ in range(rows_needed):
                    line = take()
                    if line is None:
                        errs.append("Input berakhir terlalu cepat saat membaca %s" % b["name"])
                        return
                    row = ints(line, per, pos, b["name"])
                    if row is None:
                        return
                    flat.extend(row)
                if gen != "perm":
                    for x in flat:
                        if not (b["min"] <= x <= hi):
                            errs.append("%s berisi %d di luar batas %d..%d" % (b["name"], x, b["min"], hi))
                            break
                if t != "matrix":
                    if gen == "asc" and flat != sorted(flat):
                        errs.append("%s harus terurut naik" % b["name"])
                    if gen == "desc" and flat != sorted(flat, reverse=True):
                        errs.append("%s harus terurut turun" % b["name"])
                    if gen == "perm" and sorted(flat) != list(range(1, len(flat) + 1)):
                        errs.append("%s harus permutasi dari 1..%d" % (b["name"], len(flat)))
                    if b.get("distinct") and len(set(flat)) != len(flat):
                        errs.append("%s harus berisi nilai berbeda semua" % b["name"])
                values[b["name"]] = flat
            elif t == "string_line":
                line = take()
                n = size_of(b["size"])
                if line is None:
                    errs.append("Input berakhir terlalu cepat saat membaca %s" % b["name"])
                elif len(line) != n:
                    errs.append("Baris %d: panjang %s harus %d (ditemukan %d)" % (pos, b["name"], n, len(line)))
                else:
                    bad = [ch for ch in line if ch not in _charset(b)]
                    if bad:
                        errs.append("Baris %d: karakter %r tidak ada di charset %s" % (pos, bad[0], b["charset"]))

    multi = fmt.get("multi")
    reps = 1
    if multi:
        line = take()
        if line is None:
            return ["Input kosong: baris pertama harus jumlah test case %s" % multi["name"]]
        row = ints(line, 1, pos, multi["name"])
        if row is not None:
            hi = hi_of(multi["name"], multi["max"])
            if not (multi["min"] <= row[0] <= hi):
                errs.append("Baris 1: %s = %d di luar batas %d..%d" % (multi["name"], row[0], multi["min"], hi))
            else:
                reps = row[0]
    for k in range(reps):
        if errs:
            break
        n0 = len(errs)
        one_case()
        if multi and len(errs) > n0:
            errs[n0] = "Kasus ke-%d: %s" % (k + 1, errs[n0])
    if not errs and pos < len(lines):
        errs.append("Ada %d baris berlebih setelah format selesai (mulai baris %d)" % (len(lines) - pos, pos + 1))
    return errs


# ----------------------------------------------------------------------------
# Rencana test case (padanan Subtask/TestGroup di tcframe)
# ----------------------------------------------------------------------------
def default_plan(engine):
    sample = ["2\n3 4\n"]
    if engine == "BatchWithSubtasks":
        return {"seed": 2024, "samples": sample, "groups": [
            {"points": 50, "overrides": {"A": 1000}, "random": 3, "min": True, "max": False, "manual": []},
            {"points": 50, "overrides": {}, "random": 4, "min": True, "max": True, "manual": []},
        ]}
    return {"seed": 2024, "samples": sample, "groups": [
        {"points": 100, "overrides": {}, "random": 6, "min": True, "max": True, "manual": []}]}


def _split_cases(v):
    """Teks (dipisah baris '---') atau list -> list input mentah."""
    if isinstance(v, str):
        v = re.split(r"(?m)^\s*---\s*$", v)
    out = []
    for item in v or []:
        item = str(item).replace("\r\n", "\n").strip("\n")
        if item.strip():
            out.append(item + "\n")
    return out


def normalize_plan(plan, fmt, engine):
    """Validasi rencana test case terhadap format. Return (plan, [error])."""
    errors = []
    plan = plan or {}
    seed = _to_int(plan.get("seed", 2024), "Seed", errors)
    samples = _split_cases(plan.get("samples", []))
    vars_ = {n: (lo, hi) for n, lo, hi, _ in format_vars(fmt)} if fmt["blocks"] else {}
    groups_in = plan.get("groups") or []
    if engine == "Batch":
        groups_in = groups_in[:1] or [{}]
    elif len(groups_in) < 1:
        errors.append("Minimal satu subtask.")
    if len(groups_in) > 25:
        errors.append("Maksimal 25 subtask (batas tcframe).")
        groups_in = groups_in[:25]
    groups = []
    for gi, g in enumerate(groups_in, 1):
        label = "Subtask %d" % gi if engine != "Batch" else "Test case"
        ov = {}
        if engine != "Batch":
            for name, val in (g.get("overrides") or {}).items():
                if str(val).strip() == "":
                    continue
                if name not in vars_:
                    errors.append("%s: variabel %r tidak ada di format input" % (label, name))
                    continue
                v = _to_int(val, "%s: batas %s" % (label, name), errors)
                if v is None:
                    continue
                lo, hi = vars_[name]
                if v < lo or v > hi:
                    errors.append("%s: batas %s=%d harus di antara %d dan %d (batas global)" % (label, name, v, lo, hi))
                elif v != hi:
                    ov[name] = v
        pts = 100 if engine == "Batch" else _to_int(g.get("points", 0), "%s: poin" % label, errors)
        rnd_n = _to_int(g.get("random", 0), "%s: jumlah acak" % label, errors)
        if rnd_n is not None and not (0 <= rnd_n <= 200):
            errors.append("%s: jumlah kasus acak harus 0..200" % label)
        manual = _split_cases(g.get("manual", []))
        gr = {"points": pts if pts is not None else 0, "overrides": ov, "random": rnd_n or 0,
              "min": bool(g.get("min")), "max": bool(g.get("max")), "manual": manual}
        if gr["random"] + int(gr["min"]) + int(gr["max"]) + len(manual) < 1:
            errors.append("%s: belum ada test case (aktifkan min/max, isi jumlah acak, atau tambah manual)" % label)
        groups.append(gr)
    # Subtask harus makin longgar (nested): batas efektif tiap variabel tidak boleh menurun.
    if engine != "Batch":
        for name, (lo, hi) in vars_.items():
            prev = None
            for gi, g in enumerate(groups, 1):
                eff = g["overrides"].get(name, hi)
                if prev is not None and eff < prev:
                    errors.append(
                        "Subtask %d: batas %s (%d) lebih KETAT dari subtask sebelumnya (%d). Judgels menganggap "
                        "subtask berikutnya selalu lebih longgar (test group k masuk ke subtask k..akhir)." % (gi, name, eff, prev))
                prev = eff
    plan_out = {"seed": seed if seed is not None else 2024, "samples": samples, "groups": groups}
    # validasi isi sample / manual terhadap format
    if fmt["blocks"] and not errors:
        for i, s in enumerate(samples, 1):
            for e in parse_input(fmt, s):
                errors.append("Sample %d: %s" % (i, e))
        for gi, g in enumerate(groups, 1):
            for i, s in enumerate(g["manual"], 1):
                for e in parse_input(fmt, s, g["overrides"]):
                    errors.append("%s, kasus manual %d: %s" % ("Subtask %d" % gi if engine != "Batch" else "Test case", i, e))
    total_cases = len(samples) + sum(g["random"] + int(g["min"]) + int(g["max"]) + len(g["manual"]) for g in groups)
    if total_cases > 500:
        errors.append("Total test case %d melebihi 500." % total_cases)
    return plan_out, errors


def plan_warnings(p):
    w = []
    if p["engine"] == "BatchWithSubtasks":
        total = sum(g["points"] for g in p["plan"]["groups"])
        if total != 100:
            w.append("Total poin subtask = %d, bukan 100." % total)
    return w


def build_cases(p):
    """Daftar semua test case yang akan dibuat (belum berisi teks untuk yang acak)."""
    plan, engine = p["plan"], p["engine"]
    cases = []
    for i, text in enumerate(plan["samples"], 1):
        cases.append({"name": "%s_sample_%d" % (CASE_NAME, i), "group": 0, "kind": "sample", "raw": text, "overrides": {}})
    for gi, g in enumerate(plan["groups"], 1):
        n = 0

        def add(kind, **kw):
            nonlocal n
            n += 1
            cases.append({"name": "%s_%d_%d" % (CASE_NAME, gi, n), "group": gi, "kind": kind,
                          "overrides": g["overrides"], **kw})

        if g["min"]:
            add("min", mode="min")
        if g["max"]:
            add("max", mode="max")
        for _ in range(g["random"]):
            add("random", mode="random")
        for text in g["manual"]:
            add("manual", raw=text)
    return cases


# ----------------------------------------------------------------------------
# Runner solusi: cpp / c / java / py  (membaca input -> membuat .out)
# ----------------------------------------------------------------------------
class RunnerError(Exception):
    pass


SOL_EXT = {".cpp": "cpp", ".cc": "cpp", ".c": "c", ".java": "java", ".py": "python"}


def safe_filename(name):
    name = os.path.basename(name or "")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name if name and not name.startswith(".") else "solution.txt"


def _sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def prepare_solution(pdir, sol):
    """Compile bila perlu. Return (cmd list untuk dijalankan, log kompilasi)."""
    src = pdir / "solution" / sol["filename"]
    if not src.exists():
        raise RunnerError("File solusi tidak ditemukan. Upload ulang di tab Solusi.")
    build = pdir / "build"
    shutil.rmtree(build, ignore_errors=True)
    build.mkdir(parents=True)
    lang = sol["lang"]
    if lang == "cpp":
        if not shutil.which("g++"):
            raise RunnerError("g++ tidak ditemukan. Install: sudo apt install g++ (atau xcode-select --install di macOS)")
        r = _sh(["g++", "-O2", "-std=c++17", "-o", str(build / "sol"), str(src)])
        if r.returncode:
            raise RunnerError("Kompilasi C++ gagal:\n" + r.stderr[-3000:])
        return [str(build / "sol")], r.stderr
    if lang == "c":
        if not shutil.which("gcc"):
            raise RunnerError("gcc tidak ditemukan. Install: sudo apt install gcc")
        r = _sh(["gcc", "-O2", "-o", str(build / "sol"), str(src), "-lm"])
        if r.returncode:
            raise RunnerError("Kompilasi C gagal:\n" + r.stderr[-3000:])
        return [str(build / "sol")], r.stderr
    if lang == "python":
        py = shutil.which("python3") or shutil.which("python")
        if not py:
            raise RunnerError("python3 tidak ditemukan.")
        return [py, str(src)], ""
    if lang == "java":
        text = src.read_text("utf-8", "replace")
        m = re.search(r"public\s+(?:final\s+|abstract\s+)?class\s+(\w+)", text) or re.search(r"\bclass\s+(\w+)", text)
        cls = m.group(1) if m else "Main"
        jsrc = build / (cls + ".java")
        shutil.copy(src, jsrc)
        if not shutil.which("java"):
            raise RunnerError("java tidak ditemukan. Install JDK 17+ (sudo apt install openjdk-17-jdk).")
        if shutil.which("javac"):
            r = _sh(["javac", "-d", str(build), str(jsrc)])
            if r.returncode:
                raise RunnerError("Kompilasi Java gagal:\n" + r.stderr[-3000:])
            return ["java", "-Xss64m", "-cp", str(build), cls], r.stderr
        return ["java", str(jsrc)], "javac tidak ada; memakai java source-launcher (butuh JDK 11+)"
    raise RunnerError("Bahasa solusi tidak didukung: %s" % lang)


def run_solution(cmd, input_bytes, timeout=None):
    timeout = timeout or RUN_TIMEOUT  # dibaca saat dipanggil agar bisa diubah lewat env STUDIO_RUN_TIMEOUT
    t0 = time.time()
    try:
        r = subprocess.run(cmd, input=input_bytes, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Time limit: solusi tidak selesai dalam %ds" % timeout, "ms": int((time.time() - t0) * 1000), "out": b""}
    ms = int((time.time() - t0) * 1000)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace")[-600:].strip()
        return {"ok": False, "error": "Runtime error (exit %d) %s" % (r.returncode, err), "ms": ms, "out": b""}
    out = r.stdout
    if out and not out.endswith(b"\n"):
        out += b"\n"
    return {"ok": True, "error": "", "ms": ms, "out": out}


# ----------------------------------------------------------------------------
# Job latar belakang (generate / import) + polling dari browser
# ----------------------------------------------------------------------------
JOBS = {}


class Job:
    def __init__(self, kind, pid):
        self.id = secrets.token_hex(6)
        self.kind, self.pid = kind, pid
        self.state = "running"  # running | done | error
        self.log, self.progress, self.result = [], 0.0, {}
        JOBS[self.id] = self

    def say(self, msg, level="info"):
        self.log.append({"t": time.strftime("%H:%M:%S"), "level": level, "msg": msg})

    def to_json(self, since=0):
        return {"id": self.id, "state": self.state, "progress": self.progress,
                "log": self.log[since:], "next": len(self.log), "result": self.result}


def start_job(kind, pid, fn):
    for j in JOBS.values():
        if j.pid == pid and j.kind == kind and j.state == "running":
            return j
    job = Job(kind, pid)

    def runner():
        try:
            fn(job)
            if job.state == "running":
                job.state = "done"
        except Exception as e:  # noqa: BLE001
            job.say(str(e) if isinstance(e, (RunnerError, GenError, StudioError)) else
                    "Error tak terduga: %s" % traceback.format_exc(limit=3), "error")
            job.state = "error"
        job.progress = 1.0

    threading.Thread(target=runner, daemon=True).start()
    return job


class StudioError(Exception):
    pass


# ----------------------------------------------------------------------------
# Generate test case: input (acak/manual/sample) -> jalankan solusi -> .out
# ----------------------------------------------------------------------------
def check_ready_to_generate(p):
    problems = []
    fmt, e1 = normalize_format(p["format"])
    if e1:
        problems += e1
    _, e2 = normalize_plan(p["plan"], fmt, p["engine"]) if not e1 else (None, [])
    problems += e2
    if not p.get("solution"):
        problems.append("Belum ada file solusi (tab Solusi).")
    return problems


def generate_all(job):
    p = load_project(job.pid)
    pdir = PROJECTS_DIR / p["id"]
    problems = check_ready_to_generate(p)
    if problems:
        for m in problems:
            job.say(m, "error")
        raise StudioError("Belum bisa generate: perbaiki %d masalah di atas." % len(problems))
    fmt = p["format"]
    job.say("Menyiapkan solusi %s ..." % p["solution"]["filename"])
    cmd, clog = prepare_solution(pdir, p["solution"])
    if clog.strip():
        job.say("Catatan kompilasi: " + clog.strip()[:400], "warn")
    tc = pdir / "tc"
    shutil.rmtree(tc, ignore_errors=True)
    tc.mkdir(parents=True)
    cases = build_cases(p)
    seed = p["plan"]["seed"]
    results, failed = [], 0
    job.say("Membuat %d test case (seed %d) ..." % (len(cases), seed))
    for i, c in enumerate(cases):
        rec = {"name": c["name"], "group": c["group"], "kind": c["kind"], "status": "OK", "error": "",
               "time_ms": 0, "in_bytes": 0, "out_bytes": 0}
        try:
            if "raw" in c:
                text = c["raw"]
            else:
                rng = random.Random("%s|%s" % (seed, c["name"]))  # kasus lama tidak berubah saat kasus baru ditambah
                text = generate_input(fmt, c["mode"], rng, c["overrides"])
                errs = parse_input(fmt, text, c["overrides"])
                if errs:  # pengaman: generator & validator harus sepakat
                    raise GenError("Input hasil generate tidak lolos validasi: " + errs[0])
            data = text.encode("utf-8")
            (tc / (c["name"] + ".in")).write_bytes(data)
            rec["in_bytes"] = len(data)
            r = run_solution(cmd, data)
            rec["time_ms"] = r["ms"]
            if not r["ok"]:
                raise GenError(r["error"])
            (tc / (c["name"] + ".out")).write_bytes(r["out"])
            rec["out_bytes"] = len(r["out"])
            if p["time_limit_ms"] and r["ms"] > p["time_limit_ms"]:
                rec["warn"] = "solusi butuh %d ms > time limit %d ms" % (r["ms"], p["time_limit_ms"])
        except GenError as e:
            rec["status"], rec["error"] = "ERROR", str(e)
            failed += 1
            (tc / (c["name"] + ".out")).unlink(missing_ok=True)
        results.append(rec)
        job.progress = (i + 1) / len(cases)
        job.say("%-14s %-7s %s" % (c["name"], c["kind"], "OK (%d ms)" % rec["time_ms"] if rec["status"] == "OK" else "GAGAL: " + rec["error"][:120]),
                "info" if rec["status"] == "OK" else "error")
    p = load_project(job.pid)
    p["generated"] = {"at": now_iso(), "cases": results, "failed": failed, "seed": seed, "engine": p["engine"]}
    if not failed:
        p["tests_config"] = None
    save_project(p)
    job.result = {"failed": failed, "total": len(results)}
    if failed:
        job.say("Selesai dengan %d kasus gagal. Perbaiki lalu generate ulang." % failed, "error")
        job.state = "error"
    else:
        job.say("Selesai: %d test case siap diimpor." % len(results), "ok")


# ----------------------------------------------------------------------------
# Ekspor: zip test data + paket tcframe
# ----------------------------------------------------------------------------
def testdata_files(p):
    """[(label, path_in, path_out)] semua pasangan test data yang siap dikirim."""
    tc = PROJECTS_DIR / p["id"] / "tc"
    if p.get("tests_config"):  # test data hasil tarikan dari Judgels: nama file bebas
        out, seen = [], set()
        for g in p["tests_config"].get("testData", []):
            for t in g.get("testCases", []):
                k = (t["input"], t["output"])
                if k not in seen and (tc / t["input"]).exists() and (tc / t["output"]).exists():
                    seen.add(k)
                    out.append((os.path.splitext(t["input"])[0], tc / t["input"], tc / t["output"]))
        return out
    gen = (p.get("generated") or {}).get("cases", [])
    names = [c["name"] for c in gen if c["status"] == "OK"]
    return [(n, tc / (n + ".in"), tc / (n + ".out")) for n in names if (tc / (n + ".in")).exists() and (tc / (n + ".out")).exists()]


def build_testdata_zip(p):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for _, fin, fout in testdata_files(p):
            z.write(fin, fin.name)
            z.write(fout, fout.name)
    return buf.getvalue()


def grading_config(p):
    """Config grading Judgels (skema sama dengan grading/config.json di data kamu & BatchWithSubtasksGradingConfig)."""
    if p.get("tests_config"):
        cfg = json.loads(json.dumps(p["tests_config"]))
        cfg["timeLimit"], cfg["memoryLimit"] = int(p["time_limit_ms"]), int(p["memory_limit_kb"])
        return cfg
    files = {n for n, _, _ in testdata_files(p)}
    cases = [c for c in (p.get("generated") or {}).get("cases", []) if c["name"] in files]
    tl, ml = int(p["time_limit_ms"]), int(p["memory_limit_kb"])
    if p["engine"] == "Batch":
        def tcs(sel, sid):
            return [{"input": c["name"] + ".in", "output": c["name"] + ".out", "subtaskIds": [sid]} for c in sel]
        return {"timeLimit": tl, "memoryLimit": ml, "testData": [
            {"id": 0, "testCases": tcs([c for c in cases if c["group"] == 0], 0)},
            {"id": -1, "testCases": tcs([c for c in cases if c["group"] != 0], -1)}]}
    k = len(p["plan"]["groups"])
    data = [{"id": 0, "testCases": [{"input": c["name"] + ".in", "output": c["name"] + ".out", "subtaskIds": [0]}
                                    for c in cases if c["group"] == 0]}]
    for g in range(1, k + 1):
        data.append({"id": g, "testCases": [
            {"input": c["name"] + ".in", "output": c["name"] + ".out", "subtaskIds": list(range(g, k + 1))}
            for c in cases if c["group"] == g]})
    return {"timeLimit": tl, "memoryLimit": ml, "subtaskPoints": [g["points"] for g in p["plan"]["groups"]],
            "testData": data}


def _ctype(lo, hi):
    return "long long" if lo < -2147483648 or hi > 2147483647 else "int"


def tcframe_spec(p):
    """Spec tcframe (spec.cpp) dari definisi GUI. EKSPERIMENTAL: sintaks mengikuti docs tcframe.toki.id."""
    fmt, plan, eng = p["format"], p["plan"], p["engine"]
    decl, fmt_lines, helpers = [], [], []
    scal = {}
    for b in fmt["blocks"]:
        t = b["type"]
        if t == "line":
            for v in b["vars"]:
                scal[v["name"]] = v
                decl.append("%s %s;" % (_ctype(v["min"], v["max"]), v["name"]))
            fmt_lines.append("LINE(%s);" % ", ".join(v["name"] for v in b["vars"]))
        elif t in ("array_line", "array_lines"):
            decl.append("vector<%s> %s;" % (_ctype(b["min"], b["max"]), b["name"]))
            fmt_lines.append("LINE(%s %% SIZE(%s));" % (b["name"], b["size"]) if t == "array_line"
                             else "LINES(%s) %% SIZE(%s);" % (b["name"], b["size"]))
        elif t == "matrix":
            decl.append("vector<vector<%s>> %s;" % (_ctype(b["min"], b["max"]), b["name"]))
            fmt_lines.append("GRID(%s) %% SIZE(%s, %s);" % (b["name"], b["rows"], b["cols"]))
        elif t == "string_line":
            decl.append("string %s;" % b["name"])
            fmt_lines.append("LINE(%s);" % b["name"])

    def cons(ov):
        out = []
        for b in fmt["blocks"]:
            if b["type"] == "line":
                for v in b["vars"]:
                    hi = ov.get(v["name"], v["max"])
                    out.append("CONS(%d <= %s && %s <= %d);" % (v["min"], v["name"], v["name"], hi))
            elif b["type"] in ("array_line", "array_lines"):
                out.append("CONS(eachElementOf(%s).isBetween(%d, %d));" % (b["name"], b["min"], ov.get(b["name"], b["max"])))
            elif b["type"] == "matrix":
                out.append("// (matriks %s: constraint elemen belum diekspor otomatis; rentang %d..%d)" % (b["name"], b["min"], ov.get(b["name"], b["max"])))
        return out

    # helper pengisi array/matriks/string di TestSpec  (mode: 0 acak, 1 min, 2 maks)
    for b in fmt["blocks"]:
        n = b.get("name")
        if b["type"] in ("array_line", "array_lines"):
            ty = _ctype(b["min"], b["max"])
            helpers.append(
                "void fill_%s(int lo, int hi, int mode) {\n"
                "        %s.clear();\n        for (int i = 0; i < (int)(%s); i++) %s.push_back(mode == 1 ? lo : mode == 2 ? hi : rnd.nextInt(lo, hi));\n"
                "%s    }" % (n, n, b["size"], n, "        sort(%s.begin(), %s.end());\n" % (n, n) if b["sorted"] else ""))
        elif b["type"] == "matrix":
            helpers.append(
                "void fill_%s(int lo, int hi, int mode) {\n"
                "        %s.assign(%s, vector<%s>(%s));\n"
                "        for (auto& row : %s) for (auto& x : row) x = mode == 1 ? lo : mode == 2 ? hi : rnd.nextInt(lo, hi);\n    }"
                % (n, n, b["rows"], _ctype(b["min"], b["max"]), b["cols"], n))
        elif b["type"] == "string_line":
            helpers.append(
                "void fill_%s(int mode) {\n        string cs = \"%s\";\n        %s.assign(%s, ' ');\n"
                "        for (auto& ch : %s) ch = mode == 1 ? cs.front() : mode == 2 ? cs.back() : cs[rnd.nextInt(0, (int)cs.size() - 1)];\n    }"
                % (n, _charset(b), n, b["size"], n))

    def case_expr(ov, mode):  # mode: 0 acak, 1 min, 2 maks
        parts = []
        for b in fmt["blocks"]:
            if b["type"] == "line":
                for v in b["vars"]:
                    hi = ov.get(v["name"], v["max"])
                    parts.append("%s = %s" % (v["name"], str(v["min"]) if mode == 1 else str(hi) if mode == 2
                                              else "rnd.nextInt(%d, %d)" % (v["min"], hi)))
            elif b["type"] in ("array_line", "array_lines", "matrix"):
                parts.append("fill_%s(%d, %d, %d)" % (b["name"], b["min"], ov.get(b["name"], b["max"]), mode))
            elif b["type"] == "string_line":
                parts.append("fill_%s(%d)" % (b["name"], mode))
        return "CASE(%s);" % ", ".join(parts)

    tl_s = max(1, -(-int(p["time_limit_ms"]) // 1000))
    ml_mb = max(1, -(-int(p["memory_limit_kb"]) // 1024))
    L = ["#include <tcframe/spec.hpp>", "using namespace tcframe;", "",
         "// Dibuat oleh Judgels Problem Studio (EKSPERIMENTAL). Soal: %s  (slug %s)" % (p["title"], p["slug"]), "",
         "class ProblemSpec : public BaseProblemSpec {", "protected:"]
    L += ["    " + d for d in decl] + ["", "    void InputFormat() {"] + ["        " + l for l in fmt_lines] + ["    }", "",
         "    void GradingConfig() {", "        TimeLimit(%d);" % tl_s, "        MemoryLimit(%d);" % ml_mb, "    }", ""]
    if eng == "Batch":
        L += ["    void Constraints() {"] + ["        " + c for c in cons({})] + ["    }"]
    else:
        L += ["    void Constraints() {"] + ["        " + c for c in cons({})] + ["    }", ""]
        for gi, g in enumerate(plan["groups"], 1):
            L += ["    void Subtask%d() {" % gi, "        Points(%d);" % g["points"]]
            L += ["        CONS(%s <= %d);" % (k, v) for k, v in g["overrides"].items()
                  if k in scal] or ["        // tanpa batasan tambahan"]
            L += ["    }", ""]
    L += ["};", "", "class TestSpec : public BaseTestSpec<ProblemSpec> {", "protected:"]
    outs = {c["name"]: (PROJECTS_DIR / p["id"] / "tc" / (c["name"] + ".out")) for c in (p.get("generated") or {}).get("cases", [])}
    for i, text in enumerate(plan["samples"], 1):
        L += ["    void SampleTestCase%d() {" % i, "        Input({"]
        L += ["            %s%s" % (json.dumps(ln), "," if k < len(text.strip("\n").split("\n")) - 1 else "")
              for k, ln in enumerate(text.strip("\n").split("\n"))]
        L += ["        });"]
        fo = outs.get("%s_sample_%d" % (CASE_NAME, i))
        if fo is not None and fo.exists():
            ol = fo.read_text("utf-8", "replace").strip("\n").split("\n")
            L += ["        Output({"] + ["            %s%s" % (json.dumps(ln), "," if k < len(ol) - 1 else "") for k, ln in enumerate(ol)] + ["        });"]
        L += ["    }", ""]
    for h in helpers:
        L += ["    " + h, ""]

    def group_body(g, ov):
        body = []
        if g["min"]:
            body.append("        " + case_expr(ov, 1))
        if g["max"]:
            body.append("        " + case_expr(ov, 2))
        body += ["        " + case_expr(ov, 0)] * g["random"]
        if g["manual"]:
            body.append("        // %d kasus manual (lihat tab Kasus di Studio) tidak diekspor otomatis" % len(g["manual"]))
        return body

    if eng == "Batch":
        L += ["    void TestCases() {"] + group_body(plan["groups"][0], {}) + ["    }"]
    else:
        k = len(plan["groups"])
        for gi, g in enumerate(plan["groups"], 1):
            L += ["    void TestGroup%d() {" % gi, "        Subtasks({%s});" % ", ".join(map(str, range(gi, k + 1)))]
            L += group_body(g, g["overrides"]) + ["    }", ""]
    L += ["};", ""]
    return "\n".join(L)


def build_tcframe_zip(p):
    sol = p.get("solution")
    spec = tcframe_spec(p)
    readme = (
        "Paket tcframe untuk soal: %s\n\n"
        "1. Pasang tcframe:  ./install_tcframe.sh   (dari folder Judgels Problem Studio), lalu:\n"
        "     export TCFRAME_HOME=<folder tcframe>\n"
        "     alias tcframe=$TCFRAME_HOME/scripts/tcframe\n"
        "2. Salin folder ini menjadi folder bernama slug soal (nama folder = slug di tcframe).\n"
        "3. Kompilasi solusi menjadi file bernama 'solution':\n"
        "     g++ -O2 -std=c++17 -o solution solution.cpp\n"
        "4. tcframe build && ./runner\n\n"
        "CATATAN: spec.cpp ini dihasilkan otomatis dan EKSPERIMENTAL (belum diuji dengan tcframe asli).\n"
        "Kasus manual tidak diekspor. Hasil resmi yang dipakai impor Judgels adalah test case dari Studio.\n" % p["title"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(p["slug"] + "/spec.cpp", spec)
        z.writestr(p["slug"] + "/README.txt", readme)
        if sol:
            f = PROJECTS_DIR / p["id"] / "solution" / sol["filename"]
            if f.exists():
                z.write(f, p["slug"] + "/" + ("solution.cpp" if sol["lang"] == "cpp" else sol["filename"]))
    return buf.getvalue()




# ============================================================================
# v2: dokumen (materi / kuis / course), media, dan konversi HTML editor -> Judgels
# ============================================================================
KINDS = {"lesson": "lsn", "quiz": "qz", "course": "crs"}
KIND_LABEL = {"lesson": "Materi", "quiz": "Kuis", "course": "Course", "problem": "Soal programming"}
DOC_ID_RE = re.compile(r"^(lsn|qz|crs)_[a-z0-9]{12}$")
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".webm", ".pdf"}


def doc_default_data(kind):
    if kind == "lesson":
        return {"html": ""}
    if kind == "quiz":
        return {"intro": "", "items": [], "editorial": ""}
    return {"description": "", "chapters": []}


def new_id(prefix):
    return "%s_%s" % (prefix, secrets.token_hex(6))


def create_doc(kind, title, slug=None, data=None):
    if kind not in KINDS:
        raise StudioError("Jenis dokumen tidak dikenal: %s" % kind)
    title = (title or "").strip()
    if not (2 <= len(title) <= 120):
        raise StudioError("Judul harus 2-120 karakter.")
    taken = {d.get("slug") for d in list_docs(kind)}
    if slug:
        slug = slug.strip()
        if not SLUG_RE.match(slug):
            raise StudioError("Slug hanya boleh huruf/angka/tanda minus, 3-75 karakter.")
        if slug in taken:
            raise StudioError("Slug %r sudah dipakai di Studio." % slug)
    else:
        slug, _ = make_ids(title, taken_slugs=taken)
    doc = {"id": new_id(KINDS[kind]), "kind": kind, "title": title, "slug": slug, "created_at": now_iso(),
           "updated_at": now_iso(), "data": data or doc_default_data(kind), "remote": None}
    save_doc(doc)
    return doc


def _doc_file(did):
    if not DOC_ID_RE.match(did or ""):
        abort(404)
    return DOCS_DIR / (did + ".json")


def load_doc(did, kind=None):
    f = _doc_file(did)
    if not f.exists():
        abort(404)
    with _lock:
        d = json.loads(f.read_text("utf-8"))
    if kind and d["kind"] != kind:
        abort(404)
    return d


def save_doc(doc, touch=True):
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    if touch:
        doc["updated_at"] = now_iso()
    f = _doc_file(doc["id"])
    tmp = f.with_suffix(".tmp")
    with _lock:
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), "utf-8")
        os.replace(tmp, f)


def list_docs(kind=None):
    out = []
    if DOCS_DIR.exists():
        for f in DOCS_DIR.glob("*.json"):
            try:
                d = json.loads(f.read_text("utf-8"))
            except ValueError:
                continue
            if not kind or d.get("kind") == kind:
                out.append(d)
    out.sort(key=lambda d: d.get("updated_at", ""), reverse=True)
    return out


def delete_doc(did):
    f = _doc_file(did)
    f.unlink(missing_ok=True)
    shutil.rmtree(MEDIA_DIR / did, ignore_errors=True)


def doc_or_project_title(ref_kind, ref_id):
    """Judul entri di course. ref_kind: lesson | quiz | problem."""
    try:
        if ref_kind == "problem":
            f = PROJECTS_DIR / ref_id / "project.json"
            return json.loads(f.read_text("utf-8"))["title"] if f.exists() else None
        f = DOCS_DIR / (ref_id + ".json")
        return json.loads(f.read_text("utf-8"))["title"] if f.exists() else None
    except (ValueError, OSError):
        return None


# ---- media -----------------------------------------------------------------
def media_dir(owner):
    if not (PID_RE.match(owner or "") or DOC_ID_RE.match(owner or "")):
        abort(404)
    return MEDIA_DIR / owner


def save_media(owner, fs):
    name = safe_filename(fs.filename)
    ext = os.path.splitext(name)[1].lower()
    if ext not in MEDIA_EXT:
        raise StudioError("Tipe file %s tidak diizinkan. Boleh: %s" % (ext or "(kosong)", ", ".join(sorted(MEDIA_EXT))))
    d = media_dir(owner)
    d.mkdir(parents=True, exist_ok=True)
    base, n = os.path.splitext(name)[0], 1
    while (d / name).exists():
        n += 1
        name = "%s-%d%s" % (base, n, ext)
    fs.save(d / name)
    return name


_MEDIA_ATTR = re.compile(r'(src|href|poster)="(?:https?://[^"/]+)?/media/([A-Za-z0-9_]+)/([^"?#]+)"')
_CODE_BLOCK = re.compile(r'<pre class="language-([A-Za-z0-9+#-]+)"[^>]*>\s*<code[^>]*>(.*?)</code>\s*</pre>', re.S)


def to_judgels_html(html, owner):
    """HTML editor -> HTML Judgels. Return (html, [nama file media yang dipakai]).
    - /media/<owner>/<file>  ->  render/<file>        (konvensi media Judgels)
    - <pre class="language-cpp"><code>..  ->  <pre data-lang="cpp">..   (RichStatementText.jsx)
    - //youtube.com -> https://youtube.com"""
    used = []

    def media(m):
        attr, who, fname = m.groups()
        if who != owner:
            return m.group(0)
        if fname not in used:
            used.append(fname)
        return '%s="render/%s"' % (attr, fname)

    html = _MEDIA_ATTR.sub(media, html or "")
    html = _CODE_BLOCK.sub(lambda m: '<pre data-lang="%s">%s</pre>' % (m.group(1), m.group(2)), html)
    html = re.sub(r'(src|href)="//', r'\1="https://', html)
    return html, used


def strip_html(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


# ---- proyek soal programming: pembuatan terpusat (dipakai form & course) ----
def create_project(title, language="id-ID", engine="Batch", time_limit_ms=2000, memory_limit_mb=256,
                   pdf_stream=None, pdf_name=None):
    title = (title or "").strip()
    if not (3 <= len(title) <= 120):
        raise StudioError("Judul soal harus 3-120 karakter.")
    if language not in LANGS or engine not in ENGINES:
        raise StudioError("Bahasa/engine tidak valid.")
    if not (100 <= int(time_limit_ms) <= 30000) or not (16 <= int(memory_limit_mb) <= 2048):
        raise StudioError("Time limit 100-30000 ms dan memory limit 16-2048 MB.")
    taken = {p["slug"] for p in list_projects()}
    slug, local_jid = make_ids(title, taken_slugs=taken)
    p = {"id": local_jid, "local_jid": local_jid, "slug": slug, "title": title, "created_at": now_iso(),
         "language": language, "engine": engine, "time_limit_ms": int(time_limit_ms),
         "memory_limit_kb": int(memory_limit_mb) * 1024, "pdf_name": None,
         "statement_mode": "pdf" if pdf_stream else "editor", "statement_html": "", "editorial_html": "",
         "format": default_format(), "plan": default_plan(engine), "solution": None, "generated": None, "judgels": None,
         "skeletons": {}, "tests_config": None}
    d = PROJECTS_DIR / local_jid
    d.mkdir(parents=True)
    if pdf_stream:
        head = pdf_stream.read(5)
        pdf_stream.seek(0)
        if head != b"%PDF-":
            shutil.rmtree(d, ignore_errors=True)
            raise StudioError("File yang dipilih bukan PDF yang valid.")
        pdf_stream.save(d / "statement.pdf") if hasattr(pdf_stream, "save") else (d / "statement.pdf").write_bytes(pdf_stream.read())
        p["pdf_name"] = safe_filename(pdf_name or "statement.pdf")
    save_project(p)
    return p


_RENDER_ATTR = re.compile(r'(src|href|poster)="render/([^"]+)"')
_PRE_LANG = re.compile(r'<pre data-lang="([A-Za-z0-9+#-]+)">(.*?)</pre>', re.S)


def from_judgels_html(html, owner):
    """HTML Judgels -> HTML editor. Kebalikan to_judgels_html. Return (html, [file media yang dirujuk])."""
    used = []

    def media(m):
        if m.group(2) not in used:
            used.append(m.group(2))
        return '%s="/media/%s/%s"' % (m.group(1), owner, m.group(2))

    html = _RENDER_ATTR.sub(media, html or "")
    html = _PRE_LANG.sub(lambda m: '<pre class="language-%s"><code>%s</code></pre>' % (m.group(1), m.group(2)), html)
    return html, used


# ---- kode awal (skeleton) untuk soal "lengkapi kode" ---------------------------------
SK_LANGS = {"cpp": ("C++", "cpp"), "c": ("C", "c"), "java": ("Java", "java"), "python": ("Python", "py")}


def skeleton_from_solution(text, lang):
    """Ubah solusi lengkap menjadi kode awal: bagian di antara JPS:BEGIN dan JPS:END diganti komentar TODO."""
    cm = "#" if lang == "python" else "//"
    out, skip = [], False
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if "JPS:BEGIN" in line:
            if not skip:
                out.append(line[:len(line) - len(line.lstrip())] + cm + " TODO: lengkapi bagian ini")
            skip = True
            continue
        if "JPS:END" in line:
            skip = False
            continue
        if not skip:
            out.append(line)
    return "\n".join(out)


def reading_boilerplate(fmt, lang):
    """Kerangka program yang SUDAH membaca masukan sesuai format input; sisanya diisi peserta."""
    if lang not in ("cpp", "python", "java"):
        raise StudioError("Pembuat kerangka otomatis tersedia untuk C++, Python, dan Java. Tulis manual untuk bahasa lain.")
    blocks = fmt["blocks"]
    decl, read = [], []
    py = lang == "python"
    if lang == "java":
        pre = ["import java.util.*;", "", "public class Main {", "    public static void main(String[] args) {", "        Scanner sc = new Scanner(System.in);"]
        post = ["", "        // TODO: lengkapi program di sini", "    }", "}"]
        ind = "        "
    elif lang == "cpp":
        pre = ["#include <iostream>", "#include <vector>", "#include <string>", "using namespace std;", "", "int main() {"]
        post = ["", "    // TODO: lengkapi program di sini", "    // cout << ... << endl;", "", "    return 0;", "}"]
        ind = "    "
    else:
        pre, post, ind = [], ["", "# TODO: lengkapi program di sini", "# print(...)"], ""

    def sz(x):
        return x

    for b in blocks:
        t = b["type"]
        if t == "line":
            names = [v["name"] for v in b["vars"]]
            if py:
                read.append("%s = map(int, input().split())" % ", ".join(names) if len(names) > 1 else "%s = int(input())" % names[0])
            elif lang == "cpp":
                for v in b["vars"]:
                    read.append("%s %s;" % (_ctype(v["min"], v["max"]), v["name"]))
                read.append("cin >> %s;" % " >> ".join(names))
            else:
                for v in b["vars"]:
                    read.append("%s %s = sc.next%s();" % ("long" if _ctype(v["min"], v["max"]) == "long long" else "int", v["name"], "Long" if _ctype(v["min"], v["max"]) == "long long" else "Int"))
        elif t in ("array_line", "array_lines"):
            n, ty = b["name"], _ctype(b["min"], b["max"])
            if py:
                read.append("%s = list(map(int, input().split()))" % n if t == "array_line" else "%s = [int(input()) for _ in range(%s)]" % (n, b["size"]))
            elif lang == "cpp":
                read.append("vector<%s> %s(%s);" % (ty, n, b["size"]))
                read.append("for (int i = 0; i < %s; i++) cin >> %s[i];" % (b["size"], n))
            else:
                jt = "long" if ty == "long long" else "int"
                read.append("%s[] %s = new %s[%s];" % (jt, n, jt, b["size"]))
                read.append("for (int i = 0; i < %s; i++) %s[i] = sc.next%s();" % (b["size"], n, "Long" if jt == "long" else "Int"))
        elif t == "matrix":
            n, ty = b["name"], _ctype(b["min"], b["max"])
            if py:
                read.append("%s = [list(map(int, input().split())) for _ in range(%s)]" % (n, b["rows"]))
            elif lang == "cpp":
                read.append("vector<vector<%s>> %s(%s, vector<%s>(%s));" % (ty, n, b["rows"], ty, b["cols"]))
                read.append("for (int i = 0; i < %s; i++) for (int j = 0; j < %s; j++) cin >> %s[i][j];" % (b["rows"], b["cols"], n))
            else:
                jt = "long" if ty == "long long" else "int"
                read.append("%s[][] %s = new %s[%s][%s];" % (jt, n, jt, b["rows"], b["cols"]))
                read.append("for (int i = 0; i < %s; i++) for (int j = 0; j < %s; j++) %s[i][j] = sc.next%s();" % (b["rows"], b["cols"], n, "Long" if jt == "long" else "Int"))
        elif t == "string_line":
            n = b["name"]
            read.append("%s = input()" % n if py else ("string %s;" % n if lang == "cpp" else "String %s = sc.next();" % n))
            if lang == "cpp":
                read.append("cin >> %s;" % n)
    multi = fmt.get("multi")
    if multi:
        T = multi["name"]
        todo = [l for l in post if "TODO" in l or l.strip().startswith(("// cout", "# print"))]
        tail = [l for l in post if l not in todo and l != ""]
        if py:
            body = ["%s = int(input())" % T, "for _ in range(%s):" % T] + ["    " + l for l in read + [""] + [t for t in todo]]
            return "\n".join(body) + "\n"
        if lang == "cpp":
            body = [ind + "int %s;" % T, ind + "cin >> %s;" % T, ind + "while (%s--) {" % T] + [ind + "    " + l for l in read + [""] + [t.strip() for t in todo]] + [ind + "}"]
        else:
            body = [ind + "int %s = sc.nextInt();" % T, ind + "while (%s-- > 0) {" % T] + [ind + "    " + l for l in read + [""] + [t.strip() for t in todo]] + [ind + "}"]
        return "\n".join(pre + body + [""] + tail) + "\n"
    body = [ind + l for l in read]
    return "\n".join(pre + body + post) + "\n"
