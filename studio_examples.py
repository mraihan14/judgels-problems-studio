# -*- coding: utf-8 -*-
"""Course contoh 'Dasar Pemrograman' (materi + kuis bundle + soal programming).
Semua item diberi tanda example=True supaya bisa dihapus sekaligus tanpa menyentuh data produksi."""
import shutil

import studio_core as C
from studio_core import StudioError

PREFIX = "[Contoh] "


def _code(lang, code):
    code = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return '<pre class="language-%s"><code>%s</code></pre>' % (lang, code)


LESSON_1 = """
<h2>Program C++ pertamamu</h2>
<p>Setiap program C++ dimulai dari fungsi <code>main</code>. Untuk mencetak tulisan ke layar kita memakai <code>cout</code>.</p>
%s
<div class="highlight"><p><strong>Petunjuk.</strong> Setiap perintah diakhiri tanda titik koma <code>;</code>. Perintah dijalankan <strong>berurutan</strong> dari atas ke bawah.</p></div>
<h3>Operator aritmetika</h3>
<table style="border-collapse: collapse; width: 100%%;" border="1"><thead><tr><th>Operator</th><th>Arti</th><th>Contoh</th><th>Hasil</th></tr></thead>
<tbody><tr><td><code>+</code></td><td>penjumlahan</td><td><code>3 + 4</code></td><td>7</td></tr>
<tr><td><code>*</code></td><td>perkalian</td><td><code>3 * 4</code></td><td>12</td></tr>
<tr><td><code>/</code></td><td>pembagian bulat (untuk int)</td><td><code>7 / 2</code></td><td>3</td></tr>
<tr><td><code>%%</code></td><td>sisa bagi</td><td><code>7 %% 2</code></td><td>1</td></tr></tbody></table>
<p>Rumus luas persegi panjang dapat ditulis $L = p \\times l$. Untuk persamaan yang lebih besar: \\[ \\sum_{i=1}^{n} i = \\frac{n(n+1)}{2} \\]</p>
<div class="spoiler">Petunjuk: apa yang tercetak oleh <code>cout &lt;&lt; 2 + 3 * 4;</code>?<div class="spoiler-content"><p>Perkalian dikerjakan lebih dulu, jadi hasilnya <strong>14</strong>, bukan 20.</p></div></div>
<p>Tips: kamu bisa menambahkan gambar, tabel, video YouTube, dan audio lewat toolbar editor.</p>
""" % _code("cpp", '#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Halo, dunia!" << endl;\n    return 0;\n}')

LESSON_2 = """
<h2>Variabel dan tipe data</h2>
<p>Variabel adalah tempat menyimpan nilai. Sebelum dipakai, variabel harus dideklarasikan lengkap dengan tipe datanya.</p>
%s
<table style="border-collapse: collapse; width: 100%%;" border="1"><thead><tr><th>Tipe</th><th>Isi</th><th>Rentang kira-kira</th></tr></thead>
<tbody><tr><td><code>int</code></td><td>bilangan bulat</td><td>$\\pm 2 \\times 10^9$</td></tr>
<tr><td><code>long long</code></td><td>bilangan bulat besar</td><td>$\\pm 9 \\times 10^{18}$</td></tr>
<tr><td><code>double</code></td><td>bilangan pecahan</td><td>presisi ~15 digit</td></tr>
<tr><td><code>string</code></td><td>teks</td><td>-</td></tr></tbody></table>
<div class="highlight"><p>Jika hasil perhitungan bisa melebihi $2 \\times 10^9$, gunakan <code>long long</code>.</p></div>
<div class="spoiler">Mengapa <code>int</code> bisa salah untuk perkalian dua bilangan 1.000.000?<div class="spoiler-content"><p>Hasilnya $10^{12}$ yang melebihi batas <code>int</code>, sehingga terjadi <em>overflow</em>.</p></div></div>
""" % _code("cpp", 'int umur = 17;\nlong long besar = 1000000LL * 1000000LL;\ndouble pi = 3.14;\nstring nama = "Budi";')

EDITORIAL_SUM = '<p>Cukup baca dua bilangan lalu cetak jumlahnya.</p>' + _code("cpp", '#include <iostream>\nusing namespace std;\nint main() {\n    int a, b;\n    cin >> a >> b;\n    cout << a + b << endl;\n}')
EDITORIAL_AREA = '<p>Luas = panjang &times; lebar. Perhatikan bahwa hasil bisa mencapai $10^{12}$ sehingga perlu <code>long long</code>.</p><div class="spoiler">Kenapa subtask 1 bisa memakai <code>int</code>?<div class="spoiler-content"><p>Karena $100 \\times 100 = 10^4$ masih jauh di bawah batas <code>int</code>.</p></div></div>'

STMT_SUM = """
<h3>Deskripsi</h3>
<p>Diberikan dua bilangan bulat $A$ dan $B$. Tentukan hasil penjumlahannya.</p>
<div class="highlight"><p><strong>Soal lengkapi kode.</strong> Editor sudah berisi kode awal; lengkapi bagian <code>TODO</code> lalu kirim.</p></div>
<h3>Format Masukan</h3><p>Satu baris berisi dua bilangan bulat $A$ dan $B$.</p>
<h3>Format Keluaran</h3><p>Satu baris berisi $A + B$.</p>
<h3>Batasan</h3><ul><li>$1 \\le A, B \\le 1000$</li></ul>
<div class="highlight"><p>Contoh masukan dan keluaran ditampilkan otomatis oleh Judgels dari test case sample.</p></div>
<div class="spoiler">Petunjuk<div class="spoiler-content"><p>Baca dengan <code>cin &gt;&gt; a &gt;&gt; b;</code> lalu cetak <code>a + b</code>.</p></div></div>
"""
STMT_AREA = """
<h3>Deskripsi</h3>
<p>Sebuah persegi panjang memiliki panjang $P$ dan lebar $L$. Hitunglah luasnya.</p>
<h3>Format Masukan</h3><p>Satu baris berisi dua bilangan bulat $P$ dan $L$.</p>
<h3>Format Keluaran</h3><p>Satu bilangan bulat: luas persegi panjang.</p>
<h3>Batasan</h3><ul><li>$1 \\le P, L \\le 10^6$</li></ul>
<h3>Subtask</h3><ol><li>(40 poin) $P, L \\le 100$</li><li>(60 poin) tanpa batasan tambahan</li></ol>
"""


def _quiz_1():
    return {"intro": "<p>Kerjakan kuis berikut untuk menguji pemahamanmu tentang keluaran program.</p>",
            "items": [
                {"id": "q1", "type": "MULTIPLE_CHOICE", "score": 4, "penalty": -1, "meta": "",
                 "html": "<p>Apa keluaran dari program berikut?</p>" + _code("cpp", '#include <iostream>\nusing namespace std;\nint main() {\n    cout << 2 + 3 * 4 << endl;\n}'),
                 "choices": [{"alias": "a", "html": "20", "correct": False}, {"alias": "b", "html": "14", "correct": True},
                             {"alias": "c", "html": "24", "correct": False}, {"alias": "d", "html": "9", "correct": False}]},
                {"id": "q2", "type": "SHORT_ANSWER", "score": 2, "penalty": 0, "meta": "", "ignore_case": True,
                 "html": "<p>Jika <code>x = 7 % 3;</code>, berapakah nilai <code>x</code>? (jawab dengan angka)</p>", "answers": ["1"]},
                {"id": "q3", "type": "SHORT_ANSWER", "score": 2, "penalty": 0, "meta": "", "ignore_case": True,
                 "html": "<p>Perintah apa yang dipakai di C++ untuk mencetak ke layar? (satu kata)</p>", "answers": ["cout", "std::cout"]},
                {"id": "q4", "type": "ESSAY", "score": 5, "penalty": 0, "meta": "",
                 "html": "<p>Jelaskan dengan kata-katamu sendiri mengapa <code>7 / 2</code> menghasilkan 3 pada tipe <code>int</code>.</p>"}],
            "editorial": '<p>Perkalian dikerjakan lebih dulu daripada penjumlahan, sehingga $2 + 3 \\times 4 = 14$.</p><div class="spoiler">Bagaimana dengan sisa bagi?<div class="spoiler-content"><p>$7 \\bmod 3 = 1$ karena $7 = 2 \\times 3 + 1$.</p></div></div>'}


def _quiz_2():
    return {"intro": "<p>Kuis singkat tentang variabel dan tipe data.</p>",
            "items": [
                {"id": "r1", "type": "MULTIPLE_CHOICE", "score": 4, "penalty": -1, "meta": "",
                 "html": "<p>Tipe data yang paling tepat untuk menyimpan hasil $10^6 \\times 10^6$ adalah ...</p>",
                 "choices": [{"alias": "a", "html": "<code>int</code>", "correct": False}, {"alias": "b", "html": "<code>long long</code>", "correct": True},
                             {"alias": "c", "html": "<code>char</code>", "correct": False}]},
                {"id": "r2", "type": "SHORT_ANSWER", "score": 2, "penalty": 0, "meta": "", "ignore_case": True,
                 "html": "<p>Tipe data apa yang dipakai untuk menyimpan teks di C++? (satu kata)</p>", "answers": ["string", "std::string"]},
                {"id": "r3", "type": "ESSAY", "score": 5, "penalty": 0, "meta": "",
                 "html": "<p>Berikan satu contoh situasi ketika <code>int</code> tidak cukup dan jelaskan alasannya.</p>"}],
            "editorial": "<p>Tipe <code>long long</code> menampung hingga sekitar $9 \\times 10^{18}$.</p>"}


def _make_project(title, statement, editorial, fmt, plan_groups, samples, engine, solution_py, skeletons=None):
    p = C.create_project(PREFIX + title, engine=engine)
    p["example"] = True
    p["statement_html"], p["editorial_html"] = statement, editorial
    p["format"], _ = C.normalize_format(fmt)
    plan = C.default_plan(engine)
    plan["samples"], plan["groups"] = samples, plan_groups
    p["plan"], errs = C.normalize_plan(plan, p["format"], engine)
    if errs:
        raise StudioError("Contoh tidak valid: %s" % errs[0])
    d = C.PROJECTS_DIR / p["id"] / "solution"
    d.mkdir(parents=True, exist_ok=True)
    (d / "solution.py").write_text(solution_py, "utf-8")
    p["solution"] = {"filename": "solution.py", "lang": "python", "uploaded_at": C.now_iso()}
    sk = {"python": C.skeleton_from_solution(solution_py, "python")}
    sk.update(skeletons or {})
    p["skeletons"] = {k: v for k, v in sk.items() if v.strip()}
    C.save_project(p)
    job = C.Job("generate", p["id"])
    C.generate_all(job)
    if job.state == "error":
        raise StudioError("Generate contoh gagal: " + "; ".join(l["msg"] for l in job.log if l["level"] == "error")[:300])
    return p["id"]


def _doc(kind, title, data):
    d = C.create_doc(kind, PREFIX + title, data=data)
    d["example"] = True
    C.save_doc(d)
    return d["id"]


def examples_exist():
    return any(d.get("example") for d in C.list_docs()) or any(p.get("example") for p in C.list_projects())


def create_example_course():
    if examples_exist():
        raise StudioError("Data contoh sudah ada. Hapus dulu lewat tombol 'Hapus data contoh' bila ingin membuat ulang.")
    f_ab = {"blocks": [{"type": "line", "vars": [{"name": "A", "min": 1, "max": 1000}, {"name": "B", "min": 1, "max": 1000}]}]}
    p1 = _make_project("Penjumlahan Dua Bilangan", STMT_SUM, EDITORIAL_SUM, f_ab,
                       [{"points": 100, "overrides": {}, "random": 5, "min": True, "max": True, "manual": []}],
                       ["3 4\n"], "Batch",
                       "a, b = map(int, input().split())\n# JPS:BEGIN\nprint(a + b)\n# JPS:END\n",
                       {"cpp": "#include <iostream>\nusing namespace std;\n\nint main() {\n    int a, b;\n    cin >> a >> b;\n    // TODO: cetak hasil a + b\n    return 0;\n}\n"})
    f_pl = {"blocks": [{"type": "line", "vars": [{"name": "P", "min": 1, "max": 1000000}, {"name": "L", "min": 1, "max": 1000000}]}]}
    p2 = _make_project("Luas Persegi Panjang", STMT_AREA, EDITORIAL_AREA, f_pl,
                       [{"points": 40, "overrides": {"P": 100, "L": 100}, "random": 3, "min": True, "max": True, "manual": []},
                        {"points": 60, "overrides": {}, "random": 4, "min": True, "max": True, "manual": []}],
                       ["3 4\n"], "BatchWithSubtasks",
                       "p, l = map(int, input().split())\n# JPS:BEGIN\nluas = p * l\n# JPS:END\nprint(luas)\n",
                       {"cpp": "#include <iostream>\nusing namespace std;\n\nint main() {\n    long long p, l;\n    cin >> p >> l;\n    long long luas = 0;\n    // TODO: hitung luas (hati-hati overflow)\n    cout << luas << endl;\n    return 0;\n}\n"})
    l1, l2 = _doc("lesson", "Program C++ Pertamamu", {"html": LESSON_1}), _doc("lesson", "Variabel dan Tipe Data", {"html": LESSON_2})
    q1, q2 = _doc("quiz", "Kuis Keluaran Program", _quiz_1()), _doc("quiz", "Kuis Variabel", _quiz_2())
    data = {"description": "<p>Belajar dasar pemrograman C++ dari nol. Course ini berisi <strong>materi</strong>, <strong>kuis</strong> (pilihan ganda, isian singkat, esai), dan <strong>soal programming</strong> dengan penilaian otomatis.</p><ul><li>Cocok untuk pemula.</li><li>Dibuat dari Judgels Problem Studio.</li></ul>",
            "chapters": [
                {"id": "c1", "name": "Keluaran dan Ekspresi Sederhana", "entries": [
                    {"kind": "lesson", "ref": l1}, {"kind": "quiz", "ref": q1}, {"kind": "problem", "ref": p1}]},
                {"id": "c2", "name": "Variabel dan Tipe Data", "entries": [
                    {"kind": "lesson", "ref": l2}, {"kind": "quiz", "ref": q2}, {"kind": "problem", "ref": p2}]}]}
    try:
        d = C.create_doc("course", PREFIX + "Dasar Pemrograman dengan C++", slug="contoh-dasar-cpp", data=data)
    except StudioError:
        d = C.create_doc("course", PREFIX + "Dasar Pemrograman dengan C++", data=data)
    d["example"] = True
    C.save_doc(d)
    return d["id"]


def delete_examples():
    n = 0
    for d in C.list_docs():
        if d.get("example"):
            C.delete_doc(d["id"])
            n += 1
    for p in C.list_projects():
        if p.get("example"):
            shutil.rmtree(C.PROJECTS_DIR / p["id"], ignore_errors=True)
            shutil.rmtree(C.MEDIA_DIR / p["id"], ignore_errors=True)
            n += 1
    return n
