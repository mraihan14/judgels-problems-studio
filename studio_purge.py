# -*- coding: utf-8 -*-
"""PURGE: mengosongkan soal / materi / course (dst.) LANGSUNG di database & folder data Judgels.

Judgels tidak punya endpoint hapus untuk soal, materi, chapter, atau course (hanya butir/media/versi), jadi purge
dilakukan lewat `docker exec` ke container MySQL dan container server Judgels.

Pengaman:
  * hanya tabel pada DAFTAR PUTIH di bawah yang disentuh (tidak pernah akun jophiel_*, pengaturan, atau kontes itu sendiri)
  * dua konfirmasi yang diverifikasi di SERVER: kode rahasia + 10 kata acak yang dibuat server
  * cadangan otomatis (mysqldump tabel terkait + tar folder soal/materi) SEBELUM menghapus; gagal cadangan = batal
  * semua perintah memakai daftar argumen (tanpa shell), password lewat variabel lingkungan"""
import re
import secrets
import shutil
import subprocess
import time

import studio_core as C
from studio_core import StudioError

CODE = "ayamkucingdanbebek-purge"
BACKUP_DIR = C.WORKSPACE / "purge-backups"

SCOPES = {
    "katalog": {
        "label": "Soal & materi (katalog)",
        "desc": "Semua soal programming/kuis, materi, penulis & tag soal, serta submission uji coba di halaman admin soal. Folder git soal dan materi di server ikut dikosongkan.",
        "tables": ["sandalphon_problem", "sandalphon_problem_partner", "sandalphon_problem_setter", "sandalphon_problem_tag",
                   "sandalphon_lesson", "sandalphon_lesson_partner", "sandalphon_programming_submission",
                   "sandalphon_programming_grading", "sandalphon_bundle_submission", "sandalphon_bundle_grading"],
        "dirs": ["problems", "lessons"],
    },
    "training": {
        "label": "Course, chapter, arsip & problem set (Training)",
        "desc": "Course, chapter beserta isinya, arsip, problem set, submission latihan, dan statistik pengguna. Kurikulum (satu baris) dipertahankan.",
        "tables": ["jerahmeel_course", "jerahmeel_course_chapter", "jerahmeel_curriculum_course", "jerahmeel_chapter",
                   "jerahmeel_chapter_dependency", "jerahmeel_chapter_lesson", "jerahmeel_chapter_problem", "jerahmeel_archive",
                   "jerahmeel_problem_set", "jerahmeel_problem_set_problem", "jerahmeel_problem_level", "jerahmeel_problem_contest",
                   "jerahmeel_programming_submission", "jerahmeel_programming_grading", "jerahmeel_bundle_submission",
                   "jerahmeel_bundle_grading", "jerahmeel_bundle_item_submission", "jerahmeel_stats_user", "jerahmeel_stats_user_problem"],
        "dirs": [],
    },
    "kontes": {
        "label": "Daftar soal & submission di KONTES",
        "desc": "Mengosongkan soal yang terpasang di semua kontes beserta submission & scoreboard-nya. Kontes, peserta, dan pengaturannya TIDAK dihapus. Disarankan dicentang bila soal dipurge, agar kontes tidak rusak (error 500) karena merujuk soal yang sudah hilang.",
        "tables": ["uriel_contest_problem", "uriel_contest_programming_submission", "uriel_contest_programming_grading",
                   "uriel_contest_bundle_item_submission", "uriel_contest_scoreboard"],
        "dirs": [],
    },
}

WORDS = ("kunci bulan sungai gunung payung jendela kopi hujan senja pelangi kebun laut pasir awan bintang roti lampu meja kursi "
         "buku tinta kertas jalan jembatan dermaga kapal perahu layang kelinci kancil harimau burung kupu madu teh susu apel mangga "
         "jeruk pisang kelapa bambu rotan batik wayang gamelan angklung rendang sambal tempe tahu bakso soto pecel gudeg lontong "
         "ketupat serabi klepon cendol dawet pempek siomay martabak terang bayangan embun fajar petang pelita mercusuar nahkoda "
         "kompas peta ransel sepatu topi jaket syal sarung peci tikar bantal selimut").split()

_PENDING = {}
_ID = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,60}$"


def _validate(cfg):
    out = {
        "db_container": (cfg.get("db_container") or "judgels-db").strip(),
        "db_name": (cfg.get("db_name") or "judgels").strip(),
        "db_password": cfg.get("db_password") or "",
        "server_container": (cfg.get("server_container") or "judgels-server").strip(),
        "data_dir": (cfg.get("data_dir") or "/judgels/server/var/data").strip().rstrip("/"),
    }
    if not re.match(_ID, out["db_container"]) or not re.match(_ID, out["server_container"]):
        raise StudioError("Nama container tidak valid (huruf, angka, titik, minus, underscore).")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", out["db_name"]):
        raise StudioError("Nama database tidak valid.")
    if not out["db_password"]:
        raise StudioError("Password root database wajib diisi (lihat DB_ROOT_PASSWORD di .env judgels-compose).")
    d = out["data_dir"]
    if not re.fullmatch(r"/[A-Za-z0-9_./-]{1,120}", d) or ".." in d.split("/") or not d.endswith("/data"):
        raise StudioError("Folder data server harus berupa path absolut yang berakhir dengan /data (default /judgels/server/var/data).")
    return out


def _run(args, input_text=None, timeout=120, binary=False):
    if not shutil.which("docker"):
        raise StudioError("Perintah 'docker' tidak ditemukan. JPS harus berjalan di komputer yang sama dengan Docker Judgels, dan docker harus ada di PATH.")
    try:
        r = subprocess.run(["docker"] + args, input=(input_text.encode() if input_text is not None else None),
                           capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise StudioError("Perintah docker melebihi batas waktu (%ds)." % timeout)
    if r.returncode:
        err = r.stderr.decode("utf-8", "replace").strip()[-400:]
        if "No such container" in err:
            raise StudioError("Container tidak ditemukan. Cek namanya dengan `docker ps` (default: judgels-db dan judgels-server).")
        if "Access denied" in err:
            raise StudioError("Password root database salah.")
        raise StudioError("docker gagal: " + err)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def _mysql(cfg, sql, timeout=300):
    return _run(["exec", "-i", "-e", "MYSQL_PWD=" + cfg["db_password"], cfg["db_container"], "mysql", "-uroot",
                 "--batch", "--skip-column-names", cfg["db_name"]], input_text=sql, timeout=timeout)


def _existing(cfg):
    out = _mysql(cfg, "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE();")
    return {l.strip() for l in out.splitlines() if l.strip()}


def _selected(scopes):
    bad = [s for s in scopes if s not in SCOPES]
    if bad or not scopes:
        raise StudioError("Pilih minimal satu cakupan yang valid.")
    tables, dirs = [], []
    for s in scopes:
        tables += [t for t in SCOPES[s]["tables"] if t not in tables]
        dirs += [d for d in SCOPES[s]["dirs"] if d not in dirs]
    return tables, dirs


def preview(cfg, scopes):
    """Hitung isi yang akan dihapus (hanya membaca) dan terbitkan token + 10 kata konfirmasi."""
    cfg = _validate(cfg)
    tables, dirs = _selected(scopes)
    have = _existing(cfg)
    tables = [t for t in tables if t in have]
    counts = {}
    if tables:
        sql = " UNION ALL ".join("SELECT '%s', COUNT(*) FROM `%s`" % (t, t) for t in tables) + ";"
        for line in _mysql(cfg, sql).splitlines():
            if "\t" in line:
                n, c = line.split("\t")
                counts[n] = int(c)
    dir_info = {}
    for d in dirs:
        out = _run(["exec", cfg["server_container"], "sh", "-c",
                    'if [ -d "%s/%s" ]; then ls -1 "%s/%s" | wc -l; else echo 0; fi' % (cfg["data_dir"], d, cfg["data_dir"], d)])
        dir_info[d] = int((out.strip() or "0").split()[0])
    token = secrets.token_urlsafe(16)
    words = [secrets.choice(WORDS) for _ in range(10)]
    _PENDING[token] = {"cfg": cfg, "scopes": list(scopes), "tables": tables, "dirs": dirs, "words": words, "exp": time.time() + 600}
    for k in [k for k, v in _PENDING.items() if v["exp"] < time.time()]:
        _PENDING.pop(k, None)
    return {"token": token, "words": words, "counts": counts, "dirs": dir_info, "total_rows": sum(counts.values()),
            "missing": [t for t in _selected(scopes)[0] if t not in have]}


def _clear_local_links():
    n = 0
    for d in C.list_docs():
        changed = bool(d.get("remote"))
        d["remote"] = None
        if d["kind"] == "course":
            for ch in d["data"]["chapters"]:
                if ch.get("remote_jid"):
                    changed = True
                ch["remote_jid"] = ch["remote_url"] = None
        if changed:
            C.save_doc(d, touch=False)
            n += 1
    for p in C.list_projects():
        if p.get("judgels"):
            p["judgels"] = None
            C.save_project(p, touch=False)
            n += 1
    return n


def execute(job, token, code, typed):
    pend = _PENDING.get(token)
    if not pend or pend["exp"] < time.time():
        raise StudioError("Sesi konfirmasi kedaluwarsa atau tidak ditemukan. Klik 'Periksa' lagi untuk membuat kata konfirmasi baru.")
    if (code or "").strip() != CODE:
        raise StudioError("Kode purge salah.")
    if [w.lower() for w in (typed or "").split()] != pend["words"]:
        raise StudioError("10 kata konfirmasi tidak cocok. Ketik persis seperti yang ditampilkan (dipisah spasi).")
    _PENDING.pop(token, None)  # sekali pakai
    cfg, tables, dirs = pend["cfg"], pend["tables"], pend["dirs"]
    ts = time.strftime("%Y%m%d-%H%M%S")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    job.say("Konfirmasi diterima. Membuat cadangan dulu ...", "warn")
    if tables:
        dump = _run(["exec", "-e", "MYSQL_PWD=" + cfg["db_password"], cfg["db_container"], "mysqldump", "-uroot", "--no-tablespaces",
                     "--skip-lock-tables", cfg["db_name"]] + tables, timeout=600, binary=True)
        if b"CREATE TABLE" not in dump:
            raise StudioError("Cadangan database tampak kosong/gagal. Purge DIBATALKAN, tidak ada yang dihapus.")
        (BACKUP_DIR / ("purge-%s.sql" % ts)).write_bytes(dump)
        job.say("Cadangan database: workspace/purge-backups/purge-%s.sql (%d KB)" % (ts, len(dump) // 1024), "ok")
    if dirs:
        tar = _run(["exec", cfg["server_container"], "sh", "-c",
                    'cd "%s" && tar -czf - $(for d in %s; do [ -d "$d" ] && echo "$d"; done)' % (cfg["data_dir"], " ".join(dirs))],
                   timeout=900, binary=True)
        if len(tar) > 20:
            (BACKUP_DIR / ("purge-%s-folder.tar.gz" % ts)).write_bytes(tar)
            job.say("Cadangan folder soal/materi: workspace/purge-backups/purge-%s-folder.tar.gz (%d KB)" % (ts, len(tar) // 1024), "ok")
    job.progress = 0.4
    if tables:
        sql = "SET FOREIGN_KEY_CHECKS=0;\n" + "\n".join("DELETE FROM `%s`;" % t for t in tables) + "\nSET FOREIGN_KEY_CHECKS=1;\n"
        _mysql(cfg, sql)
        job.say("Menghapus isi %d tabel ..." % len(tables))
        left = {}
        for line in _mysql(cfg, " UNION ALL ".join("SELECT '%s', COUNT(*) FROM `%s`" % (t, t) for t in tables) + ";").splitlines():
            if "\t" in line:
                n, c = line.split("\t")
                if int(c):
                    left[n] = int(c)
        if left:
            raise StudioError("Beberapa tabel masih berisi data setelah dihapus: %s" % left)
        job.say("Semua tabel terpilih kini kosong.", "ok")
    job.progress = 0.7
    for d in dirs:
        _run(["exec", cfg["server_container"], "sh", "-c",
              'if [ -d "%s/%s" ]; then find "%s/%s" -mindepth 1 -maxdepth 1 -exec rm -rf {} +; fi' % (cfg["data_dir"], d, cfg["data_dir"], d)], timeout=600)
        job.say("Folder %s/%s dikosongkan." % (cfg["data_dir"], d), "ok")
    n = _clear_local_links() if ({"katalog", "training"} & set(pend["scopes"])) else 0
    if n:
        job.say("Tautan Judgels pada %d item di JPS dihapus (isi JPS tetap utuh; Terbitkan akan membuat ulang di Judgels)." % n, "ok")
    job.say("PURGE SELESAI. Cadangan ada di workspace/purge-backups/. Disarankan restart: docker restart %s" % cfg["server_container"], "ok")
    job.result = {"backup": ts}
