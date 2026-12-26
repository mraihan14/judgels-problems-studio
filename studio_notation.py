# -*- coding: utf-8 -*-
"""Ketik format input seperti di soal, JPS mengenali strukturnya.

    [T]                 -> baris pertama = jumlah test case T; sisa format diulang T kali
    N A B C             -> HURUF BESAR = variabel (skalar)
    a1 a2 ... aN        -> huruf kecil + indeks = ARRAY bernama a, ukuran N     (cukup ditulis:  aN)
    aNM                 -> matriks/grid a, N baris x M kolom
    a1 / a2 / ... / aN  -> (tiap elemen di baris sendiri) array dengan satu elemen per baris
    "sN"                -> string s sepanjang N

Hasilnya kerangka format (belum ada batas); batas diisi lewat tabel di UI."""
import re

import studio_core as C

SCALAR_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
ARR_RE = re.compile(r"^([a-z][a-z_]*?)([A-Z0-9_]+)$")
IDX_RE = re.compile(r"^([a-z][a-z_]*?)(\d+)$")
MULTI_RE = re.compile(r"^\[([A-Za-z][A-Za-z0-9_]*)\]$")
STR_RE = re.compile(r"""^["']([a-z][a-z_]*?)([A-Z0-9_]+)["']$""")


def _split_scalars(suffix, known):
    """'NM' -> ['N','M'] bila N dan M sudah didefinisikan; None bila tidak bisa."""
    names = sorted(known, key=len, reverse=True)

    def rec(rest):
        if not rest:
            return []
        for n in names:
            if rest.startswith(n):
                r = rec(rest[len(n):])
                if r is not None:
                    return [n] + r
        return None
    return rec(suffix) if suffix else None


def parse_notation(text):
    """Return (draft_format, errors, notes)."""
    errors, notes, blocks, known = [], [], [], []
    seen_names = set()
    raw = [l.strip() for l in (text or "").replace("\r", "").split("\n")]
    lines = [(n + 1, l) for n, l in enumerate(raw) if l]
    if not lines:
        return {"blocks": [], "multi": None}, ["Tulis format masukan dulu (lihat Panduan)."], notes
    multi = None
    m = MULTI_RE.match(lines[0][1])
    if m:
        multi = {"name": m.group(1), "min": "", "max": ""}
        seen_names.add(m.group(1))
        notes.append("[%s]: input diawali jumlah test case %s, lalu format di bawah diulang %s kali." % (m.group(1), m.group(1), m.group(1)))
        lines = lines[1:]
    elif lines[0][1].startswith("["):
        errors.append("Baris %d: penulisan [T] salah. Contoh yang benar: [T]  (huruf, dalam kurung siku, sendirian di baris pertama)." % lines[0][0])

    def size_of(s, ln, label):
        if s.isdigit():
            return s
        if s in known:
            return s
        errors.append("Baris %d: ukuran %r untuk %s belum didefinisikan. Tulis variabel %s (huruf besar) di baris SEBELUM ini." % (ln, s, label, s))
        return s

    def claim(name, ln):
        if name in seen_names:
            errors.append("Baris %d: nama %r dipakai dua kali." % (ln, name))
        seen_names.add(name)

    i = 0
    while i < len(lines):
        ln, line = lines[i]
        toks = line.split()
        # 1. string
        ms = STR_RE.match(line)
        if ms and len(toks) == 1:
            name, size = ms.group(1), ms.group(2)
            claim(name, ln)
            blocks.append({"type": "string_line", "name": name, "size": size_of(size, ln, "string " + name), "charset": "lower", "custom": ""})
            notes.append("Baris %d: string %s sepanjang %s." % (ln, name, size))
            i += 1
            continue
        # 2. baris variabel (huruf besar)
        if all(SCALAR_RE.match(t) for t in toks):
            vs = []
            for t in toks:
                claim(t, ln)
                known.append(t)
                vs.append({"name": t, "min": "", "max": ""})
            blocks.append({"type": "line", "vars": vs})
            notes.append("Baris %d: variabel %s." % (ln, ", ".join(toks)))
            i += 1
            continue
        # 3. array vertikal: a1 / ... / aN
        mi = IDX_RE.match(line) if len(toks) == 1 else None
        if mi:
            name = mi.group(1)
            j, end = i + 1, None
            while j < len(lines):
                t = lines[j][1].split()
                if len(t) == 1 and t[0] == "...":
                    j += 1
                    continue
                if len(t) == 1 and t[0].startswith(name) and IDX_RE.match(t[0]) and IDX_RE.match(t[0]).group(1) == name:
                    j += 1
                    continue
                if len(t) == 1 and t[0].startswith(name) and t[0][len(name):] in known:
                    end = j
                    break
                break
            if end is None:
                errors.append("Baris %d: array vertikal %s belum diakhiri baris %s<ukuran>, mis. %sN." % (ln, name, name, name))
                i += 1
                continue
            size = lines[end][1][len(name):]
            claim(name, ln)
            blocks.append({"type": "array_lines", "name": name, "size": size, "min": "", "max": "", "gen": "random", "code": "", "sorted": False, "distinct": False})
            notes.append("Baris %d-%d: array %s (%s elemen), satu elemen per baris." % (ln, lines[end][0], name, size))
            i = end + 1
            continue
        # 4. array/matriks horizontal: a1 a2 ... aN | aN | aNM
        real = [t for t in toks if t != "..."]
        ma = [ARR_RE.match(t) or IDX_RE.match(t) for t in real]
        if real and all(ma):
            names = {x.group(1) for x in ma}
            if len(names) != 1:
                errors.append("Baris %d: satu baris array hanya boleh memuat satu nama array (ditemukan: %s)." % (ln, ", ".join(sorted(names))))
                i += 1
                continue
            name = names.pop()
            suffix = ma[-1].group(2)
            parts = [suffix] if suffix.isdigit() else _split_scalars(suffix, known)
            if parts is None:
                errors.append("Baris %d: ukuran %r pada %r tidak dikenali. Ukuran harus variabel huruf besar yang sudah ditulis di atas (mis. N atau NM untuk grid)." % (ln, suffix, real[-1]))
                i += 1
                continue
            claim(name, ln)
            if len(parts) == 2 and len(real) == 1:
                blocks.append({"type": "matrix", "name": name, "rows": parts[0], "cols": parts[1], "min": "", "max": ""})
                notes.append("Baris %d: grid %s dengan %s baris x %s kolom." % (ln, name, parts[0], parts[1]))
            elif len(parts) == 1:
                blocks.append({"type": "array_line", "name": name, "size": parts[0], "min": "", "max": "", "gen": "random", "code": "", "sorted": False, "distinct": False})
                notes.append("Baris %d: array %s (%s elemen) dalam satu baris." % (ln, name, parts[0]))
            else:
                errors.append("Baris %d: ukuran %r terlalu banyak variabel. Array cukup satu ukuran (aN), grid dua (aNM)." % (ln, suffix))
            i += 1
            continue
        errors.append("Baris %d: tidak dikenali: %r. Huruf BESAR = variabel, huruf kecil + ukuran = array (lihat Panduan)." % (ln, line))
        i += 1
    if not blocks and not errors:
        errors.append("Tidak ada baris format yang dikenali.")
    return {"blocks": blocks, "multi": multi}, errors, notes


def format_to_notation(fmt):
    """Kebalikan: tampilkan format yang ada sebagai teks notasi (untuk diedit ulang)."""
    out = []
    if fmt.get("multi"):
        out.append("[%s]" % fmt["multi"]["name"])
    for b in fmt["blocks"]:
        t = b["type"]
        if t == "line":
            out.append(" ".join(v["name"] for v in b["vars"]))
        elif t == "array_line":
            out.append("%s1 %s2 ... %s%s" % (b["name"], b["name"], b["name"], b["size"]))
        elif t == "array_lines":
            out += ["%s1" % b["name"], "...", "%s%s" % (b["name"], b["size"])]
        elif t == "matrix":
            out.append("%s%s%s" % (b["name"], b["rows"], b["cols"]))
        elif t == "string_line":
            out.append('"%s%s"' % (b["name"], b["size"]))
    return "\n".join(out)
