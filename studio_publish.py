# -*- coding: utf-8 -*-
"""Koneksi ke Judgels + alur publish (soal programming, materi, kuis, course).

Endpoint dibaca dari judgels-master.zip (modul API client judgels-client/src/modules/api/*.js
dan resource Java di judgels-server-app). Semua perubahan konten Judgels bersifat 'clone lokal' per user
sehingga setiap entitas harus di-COMMIT agar terlihat oleh pengguna lain / grader.
"""
import re
import secrets

import requests

import studio_core as C
from studio_core import StudioError

# Sesi koneksi ke Judgels. Password hanya hidup di memori proses ini, tidak pernah ditulis ke disk.
SESSION = {"url": "", "username": "", "password": ""}


class JudgelsError(StudioError):
    pass


class SlugTaken(JudgelsError):
    pass


def alias_for(i):
    """0 -> A, 25 -> Z, 26 -> AA ..."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


class JudgelsClient:
    def __init__(self, base_url):
        base = (base_url or "").strip().rstrip("/")
        if not re.match(r"^https?://", base):
            base = "http://" + base
        self.base, self.api, self.token = base, base + "/api", None
        self.s = requests.Session()

    def _req(self, method, path, expect_json=False, timeout=120, **kw):
        headers = kw.pop("headers", {})
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        try:
            r = self.s.request(method, self.api + path, headers=headers, timeout=timeout, **kw)
        except requests.ConnectionError:
            raise JudgelsError("Tidak bisa terhubung ke %s. Pastikan Judgels jalan dan URL benar." % self.base)
        except requests.Timeout:
            raise JudgelsError("Timeout saat %s %s" % (method, path))
        if r.status_code >= 400:
            body = r.text[:300].replace("\n", " ")
            if r.status_code == 400 and "SlugAlreadyExists" in body:
                raise SlugTaken(body)
            raise JudgelsError("%s %s -> HTTP %d: %s" % (method, path, r.status_code, body))
        if expect_json:
            return r.json() if r.content else {}
        return r

    # --- sesi
    def login(self, username, password):
        try:
            d = self._req("POST", "/v2/session/login", expect_json=True,
                          json={"usernameOrEmail": username, "password": password})
        except JudgelsError as e:
            if any(c in str(e) for c in ("HTTP 403", "HTTP 401", "HTTP 400")):
                raise JudgelsError("Login ditolak: username/password salah.  (%s)" % e)
            raise
        self.token = d["token"]

    # --- soal (programming & bundle)
    def create_problem(self, slug, engine, note, language):
        return self._req("POST", "/v4/problems", expect_json=True, json={
            "slug": slug, "gradingEngine": engine, "additionalNote": note, "initialLanguage": language})

    def update_statement(self, jid, language, title, text):
        self._req("POST", "/v4/problems/%s/statement" % jid, params={"language": language}, json={"title": title, "text": text})

    def delete_problem_media(self, jid, filename):
        self._req("DELETE", "/v4/problems/%s/statement/media/%s" % (jid, filename))

    def upload_problem_media(self, jid, filename, data):
        self._req("POST", "/v4/problems/%s/statement/media" % jid, files={"file": (filename, data, "application/octet-stream")})

    def upload_testdata_zip(self, jid, data):
        self._req("POST", "/v4/problems/%s/grading/test-data/zip" % jid, files={"file": ("testdata.zip", data, "application/zip")}, timeout=600)

    def upload_testdata_file(self, jid, filename, data):
        self._req("POST", "/v4/problems/%s/grading/test-data" % jid, files={"file": (filename, data, "application/octet-stream")})

    def list_testdata(self, jid):
        return {f["name"] for f in self._req("GET", "/v4/problems/%s/grading/test-data" % jid, expect_json=True).get("data", [])}

    def put_config(self, jid, engine, config):
        self._req("PUT", "/v4/problems/%s/grading/config" % jid, json={"engine": engine, "config": config})

    def get_config(self, jid):
        return self._req("GET", "/v4/problems/%s/grading/config" % jid, expect_json=True)

    def commit_problem(self, jid, title, description):
        self._req("POST", "/v4/problems/%s/versions/local/commit" % jid, json={"title": title, "description": description})

    # --- ulasan (editorial)
    def has_editorial(self, jid):
        return bool(self._req("GET", "/v4/problems/%s/editorial/exists" % jid, expect_json=True))

    def create_editorial(self, jid, language):
        self._req("POST", "/v4/problems/%s/editorial" % jid, json={"initialLanguage": language})

    def update_editorial(self, jid, language, text):
        self._req("PUT", "/v4/problems/%s/editorial" % jid, params={"language": language}, json={"text": text})

    def upload_editorial_media(self, jid, filename, data):
        self._req("POST", "/v4/problems/%s/editorial/media" % jid, files={"file": (filename, data, "application/octet-stream")})

    # --- item bundle
    def list_items(self, jid, language):
        return self._req("GET", "/v4/problems/%s/items" % jid, params={"language": language}, expect_json=True).get("data", [])

    def create_item(self, jid, typ):
        return self._req("POST", "/v4/problems/%s/items" % jid, expect_json=True, json={"type": typ})

    def update_item(self, jid, item_jid, language, body):
        self._req("PUT", "/v4/problems/%s/items/%s" % (jid, item_jid), params={"language": language}, json=body)

    def delete_item(self, jid, item_jid):
        self._req("DELETE", "/v4/problems/%s/items/%s" % (jid, item_jid))

    # --- materi (lesson)
    def create_lesson(self, slug, note, language):
        return self._req("POST", "/v4/lessons", expect_json=True, json={"slug": slug, "additionalNote": note, "initialLanguage": language})

    def update_lesson_statement(self, jid, language, title, text):
        self._req("POST", "/v4/lessons/%s/statement" % jid, params={"language": language}, json={"title": title, "text": text})

    def upload_lesson_media(self, jid, filename, data):
        self._req("POST", "/v4/lessons/%s/statement/media" % jid, files={"file": (filename, data, "application/octet-stream")})

    def commit_lesson(self, jid, title, description):
        self._req("POST", "/v4/lessons/%s/versions/local/commit" % jid, json={"title": title, "description": description})

    # --- chapter & course
    def create_chapter(self, name):
        return self._req("POST", "/v2/chapters", expect_json=True, json={"name": name})

    def update_chapter(self, jid, name):
        self._req("POST", "/v2/chapters/%s" % jid, json={"name": name})

    def set_chapter_lessons(self, jid, data):
        self._req("PUT", "/v2/chapters/%s/lessons" % jid, json=data)

    def set_chapter_problems(self, jid, data):
        self._req("PUT", "/v2/chapters/%s/problems" % jid, json=data)

    def create_course(self, slug, name, description):
        return self._req("POST", "/v2/courses", expect_json=True, json={"slug": slug, "name": name, "description": description})

    def update_course(self, jid, name, description):
        self._req("POST", "/v2/courses/%s" % jid, json={"name": name, "description": description})

    def set_course_chapters(self, jid, data):
        self._req("PUT", "/v2/courses/%s/chapters" % jid, json=data)

    def get_course_by_slug(self, slug):
        return self._req("GET", "/v2/courses/slug/%s" % slug, expect_json=True)

    # --- monitor
    def get(self, path, **params):
        return self._req("GET", path, expect_json=True, params={k: v for k, v in params.items() if v not in (None, "")})


def connect(job=None):
    """Buat klien yang sudah login memakai SESSION. Dipakai semua publisher & monitor."""
    if not SESSION["url"] or not SESSION["password"]:
        raise StudioError("Belum terhubung ke Judgels. Buka menu Pengaturan dan isi URL, username, password.")
    c = JudgelsClient(SESSION["url"])
    c.login(SESSION["username"], SESSION["password"])
    return c


def _commit(job, fn, label, strict):
    """Commit versi. Entitas BARU yang gagal di-commit tidak bisa dibaca peserta (server error 500), jadi dianggap gagal."""
    try:
        fn()
    except JudgelsError as e:
        if strict:
            raise JudgelsError("%s dibuat tetapi GAGAL di-commit sehingga belum bisa dipakai peserta: %s" % (label, str(e)[:200]))
        job.say("Commit %s: %s" % (label, str(e)[:160]), "warn")


def _note(owner_id):
    return "Dibuat dengan Judgels Problem Studio | ID lokal: %s" % owner_id


def _upload_all(owner, used, uploader, job):
    d = C.media_dir(owner)
    for fname in used:
        f = d / fname
        if not f.exists():
            job.say("Media %s dirujuk di teks tapi file tidak ada di Studio; dilewati." % fname, "warn")
            continue
        uploader(fname, f.read_bytes())


# ----------------------------------------------------------------------------
# Soal programming
# ----------------------------------------------------------------------------
def statement_html_pdf(pdf_name):
    return ('<p><a href="render/%(f)s" target="_blank">Unduh soal (PDF)</a></p>\n'
            '<embed src="render/%(f)s" type="application/pdf" width="100%%" height="900"></embed>\n') % {"f": pdf_name}


def publish_project(job, c, p, quiet=False):
    """Buat/perbarui soal programming di Judgels. Return jid."""
    pdir = C.PROJECTS_DIR / p["id"]
    gen = p.get("generated") or {}
    if not gen.get("cases") or gen.get("failed"):
        raise StudioError("Soal '%s': test case belum siap. Jalankan Generate sampai semua kasus OK." % p["title"])
    if gen.get("engine") != p["engine"]:
        raise StudioError("Soal '%s': engine diubah setelah generate terakhir. Generate ulang dulu." % p["title"])
    files = C.testdata_files(p)
    if not files:
        raise StudioError("Soal '%s': tidak ada file test data. Generate ulang." % p["title"])
    used = []
    if p.get("statement_mode") == "editor":
        text, used = C.to_judgels_html(p.get("statement_html", ""), p["id"])
        if not C.strip_html(text):
            raise StudioError("Soal '%s': teks soal masih kosong (tab Soal)." % p["title"])
    else:
        if not (pdir / "statement.pdf").exists():
            raise StudioError("Soal '%s': file PDF tidak ada." % p["title"])
        text = statement_html_pdf("statement.pdf")

    remote = p.get("judgels") or {}
    slug = remote.get("slug") or p["slug"]
    jid = remote.get("jid")
    if jid and remote.get("url") != c.base:
        job.say("Soal '%s' pernah diterbitkan ke server lain (%s); dibuat baru di server ini." % (p["title"], remote.get("url")), "warn")
        jid = None
    is_new = not jid
    if jid:
        job.say("Soal '%s': memperbarui yang sudah ada (%s)" % (p["title"], slug))
    else:
        try:
            jid = c.create_problem(slug, p["engine"], _note(p["local_jid"]), p["language"])["jid"]
        except SlugTaken:
            slug = "%s-%s" % (slug[:60], secrets.token_hex(3))
            job.say("Slug sudah dipakai di Judgels, memakai slug baru: %s" % slug, "warn")
            jid = c.create_problem(slug, p["engine"], _note(p["local_jid"]), p["language"])["jid"]
        job.say("Soal '%s' dibuat (JID dari server: %s)" % (p["title"], jid), "ok")

    c.update_statement(jid, p["language"], p["title"], text)
    if p.get("statement_mode") == "editor":
        _upload_all(p["id"], used, lambda n, b: c.upload_problem_media(jid, n, b), job)
    else:
        c.upload_problem_media(jid, "statement.pdf", (pdf_path := pdir / "statement.pdf").read_bytes())

    want = {f.name for _, fin, fout in files for f in (fin, fout)}
    have = set()
    try:
        c.upload_testdata_zip(jid, C.build_testdata_zip(p))
        have = c.list_testdata(jid)
    except JudgelsError as e:
        job.say("Unggah zip gagal (%s)" % str(e)[:140], "warn")
    if not want <= have:
        job.say("Mengunggah test data satu per satu ...", "warn")
        for n, fin, fout in files:
            c.upload_testdata_file(jid, fin.name, fin.read_bytes())
            c.upload_testdata_file(jid, fout.name, fout.read_bytes())
        if not want <= c.list_testdata(jid):
            raise JudgelsError("Test data di server masih kurang untuk soal '%s'." % p["title"])
    # kode awal ("lengkapi kode"): file media bernama skeleton.<ekstensi>, dibaca Judgels per bahasa
    prev_sk = set((remote.get("skeletons") or []) if remote.get("url") == c.base else [])
    sk_now = set()
    for lang, code in (p.get("skeletons") or {}).items():
        if lang in C.SK_LANGS and (code or "").strip():
            fname = "skeleton.%s" % C.SK_LANGS[lang][1]
            c.upload_problem_media(jid, fname, code.replace("\r\n", "\n").encode("utf-8"))
            sk_now.add(fname)
    for gone in prev_sk - sk_now:
        try:
            c.delete_problem_media(jid, gone)
        except JudgelsError:
            pass
    if sk_now:
        job.say("Kode awal terkirim: %s" % ", ".join(sorted(sk_now)))
    cfg = C.grading_config(p)
    c.put_config(jid, p["engine"], cfg)

    ed = (p.get("editorial_html") or "").strip()
    if C.strip_html(ed):
        etext, eused = C.to_judgels_html(ed, p["id"])
        if not c.has_editorial(jid):
            c.create_editorial(jid, p["language"])
        c.update_editorial(jid, p["language"], etext)
        _upload_all(p["id"], eused, lambda n, b: c.upload_editorial_media(jid, n, b), job)
    _commit(job, lambda: c.commit_problem(jid, "Dipublikasikan dari JPS", "ID lokal %s" % p["local_jid"]),
            "soal '%s'" % p["title"], strict=is_new)
    n_cases = sum(len(g["testCases"]) for g in cfg["testData"])
    p = C.load_project(p["id"])
    p["judgels"] = {"jid": jid, "slug": slug, "url": c.base, "link": "%s/admin/problems/%s" % (c.base, slug),
                    "at": p.get("updated_at", ""), "test_cases": n_cases, "engine": p["engine"],
                    "skeletons": sorted(sk_now)}
    C.save_project(p, touch=False)
    job.say("Soal '%s' siap (%d test case)." % (p["title"], n_cases), "ok")
    return jid


# ----------------------------------------------------------------------------
# Materi
# ----------------------------------------------------------------------------
def publish_lesson(job, c, doc):
    text, used = C.to_judgels_html(doc["data"].get("html", ""), doc["id"])
    if not C.strip_html(text) and "<img" not in text and "<iframe" not in text:
        raise StudioError("Materi '%s' masih kosong." % doc["title"])
    lang = C.load_settings().get("language", "id-ID")
    remote = doc.get("remote") or {}
    jid, slug = remote.get("jid"), remote.get("slug") or doc["slug"]
    if jid and remote.get("url") != c.base:
        jid = None
    is_new = not jid
    if not jid:
        try:
            jid = c.create_lesson(slug, _note(doc["id"]), lang)["jid"]
        except SlugTaken:
            slug = "%s-%s" % (slug[:60], secrets.token_hex(3))
            jid = c.create_lesson(slug, _note(doc["id"]), lang)["jid"]
        job.say("Materi '%s' dibuat (JID: %s)" % (doc["title"], jid), "ok")
    else:
        job.say("Materi '%s': memperbarui yang sudah ada" % doc["title"])
    c.update_lesson_statement(jid, lang, doc["title"], text)
    _upload_all(doc["id"], used, lambda n, b: c.upload_lesson_media(jid, n, b), job)
    _commit(job, lambda: c.commit_lesson(jid, "Dipublikasikan dari JPS", "ID lokal %s" % doc["id"]), "materi '%s'" % doc["title"], strict=is_new)
    doc = C.load_doc(doc["id"])
    doc["remote"] = {"jid": jid, "slug": slug, "url": c.base, "at": doc["updated_at"]}
    C.save_doc(doc, touch=False)
    return slug


# ----------------------------------------------------------------------------
# Kuis (bundle)
# ----------------------------------------------------------------------------
def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def item_body(it, owner, used):
    """Item Studio -> body PUT item Judgels (config polimorfik, lihat ProblemItemUpdateData)."""
    def h(x):
        t, u = C.to_judgels_html(x or "", owner)
        used.extend(f for f in u if f not in used)
        return t

    typ = it["type"]
    cfg = {"statement": h(it.get("html"))}
    if typ == "MULTIPLE_CHOICE":
        cfg.update(score=_num(it.get("score"), 4.0), penalty=_num(it.get("penalty"), -1.0), choices=[
            {"alias": ch.get("alias") or chr(97 + i), "content": h(ch.get("html")), "isCorrect": bool(ch.get("correct"))}
            for i, ch in enumerate(it.get("choices", []))])
    elif typ == "SHORT_ANSWER":
        answers = [a.strip() for a in (it.get("answers") or []) if a and a.strip()]
        if (it.get("regex") or "").strip():
            pat = it["regex"].strip()
        else:
            pat = "|".join(re.escape(a) for a in answers)
            pat = ("(?i)(?:" if it.get("ignore_case", True) else "(?:") + pat + ")"
        cfg.update(score=_num(it.get("score"), 1.0), penalty=_num(it.get("penalty"), 0.0),
                   inputValidationRegex=it.get("input_regex") or ".*", gradingRegex=pat)
    elif typ == "ESSAY":
        cfg.update(score=_num(it.get("score"), 1.0))
    return {"type": typ, "meta": it.get("meta") or "", "config": cfg}


def validate_quiz(doc):
    errs = []
    items = doc["data"].get("items", [])
    if not any(i["type"] != "STATEMENT" for i in items):
        errs.append("Kuis belum punya soal (tambahkan pilihan ganda / isian singkat / esai).")
    for n, it in enumerate(items, 1):
        label = "Butir %d" % n
        if not C.strip_html(it.get("html")) and "<img" not in (it.get("html") or ""):
            errs.append("%s: teks pertanyaan kosong." % label)
        if it["type"] == "MULTIPLE_CHOICE":
            ch = it.get("choices", [])
            if len(ch) < 2:
                errs.append("%s: pilihan ganda butuh minimal 2 opsi." % label)
            if not any(c.get("correct") for c in ch):
                errs.append("%s: belum ada opsi yang ditandai benar." % label)
        if it["type"] == "SHORT_ANSWER" and not (it.get("regex") or "").strip() and not [a for a in (it.get("answers") or []) if a and a.strip()]:
            errs.append("%s: isian singkat butuh minimal satu jawaban benar." % label)
    return errs


def publish_quiz(job, c, doc):
    errs = validate_quiz(doc)
    if errs:
        raise StudioError("Kuis '%s' belum lengkap: " % doc["title"] + " | ".join(errs))
    lang = C.load_settings().get("language", "id-ID")
    remote = doc.get("remote") or {}
    jid, slug = remote.get("jid"), remote.get("slug") or doc["slug"]
    if jid and remote.get("url") != c.base:
        jid = None
    is_new = not jid
    if not jid:
        try:
            jid = c.create_problem(slug, "Bundle", _note(doc["id"]), lang)["jid"]
        except SlugTaken:
            slug = "%s-%s" % (slug[:60], secrets.token_hex(3))
            jid = c.create_problem(slug, "Bundle", _note(doc["id"]), lang)["jid"]
        job.say("Kuis '%s' dibuat (JID: %s)" % (doc["title"], jid), "ok")
    else:
        job.say("Kuis '%s': memperbarui yang sudah ada (butir lama diganti)" % doc["title"])
        for old in c.list_items(jid, lang):
            c.delete_item(jid, old["jid"])
    used = []
    intro, u = C.to_judgels_html(doc["data"].get("intro", ""), doc["id"])
    used += u
    c.update_statement(jid, lang, doc["title"], intro or "<p></p>")
    for it in doc["data"]["items"]:
        created = c.create_item(jid, it["type"])
        c.update_item(jid, created["jid"], lang, item_body(it, doc["id"], used))
    _upload_all(doc["id"], used, lambda n, b: c.upload_problem_media(jid, n, b), job)
    ed = doc["data"].get("editorial", "")
    if C.strip_html(ed):
        etext, eused = C.to_judgels_html(ed, doc["id"])
        if not c.has_editorial(jid):
            c.create_editorial(jid, lang)
        c.update_editorial(jid, lang, etext)
        _upload_all(doc["id"], eused, lambda n, b: c.upload_editorial_media(jid, n, b), job)
    _commit(job, lambda: c.commit_problem(jid, "Dipublikasikan dari JPS", "ID lokal %s" % doc["id"]), "kuis '%s'" % doc["title"], strict=is_new)
    doc = C.load_doc(doc["id"])
    doc["remote"] = {"jid": jid, "slug": slug, "url": c.base, "at": doc["updated_at"]}
    C.save_doc(doc, touch=False)
    job.say("Kuis '%s' siap (%d butir)." % (doc["title"], len(doc["data"]["items"])), "ok")
    return slug


# ----------------------------------------------------------------------------
# Course
# ----------------------------------------------------------------------------
def course_problems(doc):
    """Semua entri course sebagai [(chapter, entry)] dengan validasi referensi."""
    out, errs = [], []
    for ch in doc["data"]["chapters"]:
        for e in ch["entries"]:
            title = C.doc_or_project_title(e["kind"], e["ref"])
            if title is None:
                errs.append("Chapter '%s': entri %s %s sudah dihapus dari Studio." % (ch["name"], e["kind"], e["ref"]))
            out.append((ch, e, title))
    return out, errs


def _needs_publish(kind, ref, c):
    if kind == "problem":
        p = C.load_project(ref)
        r = p.get("judgels")
        return not r or r.get("url") != c.base or (p.get("updated_at") or "") > r.get("at", "")
    d = C.load_doc(ref)
    r = d.get("remote")
    return not r or r.get("url") != c.base or d.get("updated_at", "") > r.get("at", "")


def _resolve_remote_course(job, c, doc):
    """Cari course ini di Judgels. Urutan: tautan tersimpan -> slug sama dengan nama sama (diadopsi, bukan dibuat ulang)."""
    remote = doc.get("remote") or {}
    if remote.get("jid") and remote.get("url") == c.base:
        return remote["jid"], remote["slug"]
    try:
        found = c.get_course_by_slug(doc["slug"])
    except JudgelsError:
        return None, None
    if (found.get("name") or "").strip() == doc["title"].strip():
        job.say("Course '%s' sudah ada di Judgels (slug %s, nama sama): memperbarui yang itu, tidak membuat baru." % (doc["title"], doc["slug"]), "warn")
        return found["jid"], found["slug"]
    raise StudioError("Slug course '%s' sudah dipakai di Judgels oleh course lain berjudul '%s'. Ganti slug course ini "
                      "(buat course baru dengan slug berbeda) atau tarik course itu lewat menu Dari Judgels." % (doc["slug"], found.get("name")))


def publish_course(job, c, doc, force=False):
    chapters = doc["data"]["chapters"]
    entries, errs = course_problems(doc)
    if errs:
        raise StudioError(" | ".join(errs))
    if not chapters:
        raise StudioError("Course belum punya chapter.")
    # periksa course lebih dulu (sebelum membuat apa pun) agar konflik slug ketahuan di awal
    cjid, cslug = _resolve_remote_course(job, c, doc)
    if cjid and any(not ch.get("remote_jid") or ch.get("remote_url") != c.base for ch in chapters):
        try:  # pakai ulang chapter yang sudah ada menurut urutannya, supaya chapter lama tidak menjadi yatim
            existing = sorted(c.get("/v2/courses/%s/chapters" % cjid).get("data", []), key=lambda x: x["alias"])
            for i, ch in enumerate(chapters):
                if (not ch.get("remote_jid") or ch.get("remote_url") != c.base) and i < len(existing):
                    ch["remote_jid"], ch["remote_url"] = existing[i]["chapterJid"], c.base
        except JudgelsError:
            pass
        C.save_doc(doc, touch=False)  # simpan tautan chapter hasil adopsi sebelum dokumen dimuat ulang
    total = len(entries) + len(chapters) + 1
    done = 0

    def tick():
        nonlocal done
        done += 1
        job.progress = min(0.97, done / total)

    # 1. terbitkan semua isi (hanya yang berubah / belum pernah diterbitkan)
    for ch, e, title in entries:
        if force or _needs_publish(e["kind"], e["ref"], c):
            job.say("Menerbitkan %s: %s ..." % (C.KIND_LABEL.get(e["kind"] if e["kind"] != "problem" else "problem", e["kind"]), title))
            if e["kind"] == "problem":
                publish_project(job, c, C.load_project(e["ref"]))
            elif e["kind"] == "lesson":
                publish_lesson(job, c, C.load_doc(e["ref"], "lesson"))
            else:
                publish_quiz(job, c, C.load_doc(e["ref"], "quiz"))
        else:
            job.say("%s: tidak berubah, dilewati." % title)
        tick()

    # 2. chapter
    doc = C.load_doc(doc["id"], "course")
    chapter_links = []
    for ci, ch in enumerate(doc["data"]["chapters"]):
        job.say("Chapter %02d: %s" % (ci + 1, ch["name"]))
        if ch.get("remote_jid") and ch.get("remote_url") == c.base:
            c.update_chapter(ch["remote_jid"], ch["name"])
        else:
            ch["remote_jid"] = c.create_chapter(ch["name"])["jid"]
            ch["remote_url"] = c.base
        lessons, problems = [], []
        for ei, e in enumerate(ch["entries"]):
            alias = alias_for(ei)  # satu urutan A,B,C... untuk semua jenis supaya urutan tampil sama seperti di Studio
            if e["kind"] == "lesson":
                lessons.append({"alias": alias, "slug": C.load_doc(e["ref"])["remote"]["slug"]})
            elif e["kind"] == "quiz":
                problems.append({"alias": alias, "slug": C.load_doc(e["ref"])["remote"]["slug"], "type": "BUNDLE"})
            else:
                problems.append({"alias": alias, "slug": C.load_project(e["ref"])["judgels"]["slug"], "type": "PROGRAMMING"})
        c.set_chapter_lessons(ch["remote_jid"], lessons)
        c.set_chapter_problems(ch["remote_jid"], problems)
        chapter_links.append({"alias": "%02d" % (ci + 1), "chapterJid": ch["remote_jid"]})
        C.save_doc(doc, touch=False)  # simpan JID chapter segera agar publish ulang tidak membuat duplikat
        tick()

    # 3. course
    desc, used = C.to_judgels_html(doc["data"].get("description", ""), doc["id"])
    if cjid:
        c.update_course(cjid, doc["title"], desc)
        job.say("Course diperbarui.")
    else:
        cslug = doc["slug"]
        cjid = c.create_course(cslug, doc["title"], desc)["jid"]
        job.say("Course dibuat.", "ok")
    c.set_course_chapters(cjid, chapter_links)
    doc["remote"] = {"jid": cjid, "slug": cslug, "url": c.base, "at": doc["updated_at"],
                     "link": "%s/courses/%s" % (c.base, cslug)}
    C.save_doc(doc, touch=False)
    job.progress = 1.0
    job.result = {"link": doc["remote"]["link"], "slug": cslug}
    job.say("SELESAI. Buka: %s" % doc["remote"]["link"], "ok")
