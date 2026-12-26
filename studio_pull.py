# -*- coding: utf-8 -*-
"""Tarik konten yang SUDAH ADA di Judgels (database Judgels) ke JPS agar bisa dibaca dan diedit.

Endpoint baca (admin) dari judgels-client/src/modules/api/*.js:
  soal     GET /v4/problems | /slug/{slug} | /{jid}/statement | /statement/media | /grading/config | /grading/test-data
           GET /{jid}/items (bundle) | /{jid}/editorial
  materi   GET /v4/lessons | /slug/{slug} | /{jid}/statement | /statement/media
  course   GET /v2/courses | /slug/{slug} | /{jid}/chapters ; GET /v2/chapters/{jid}/lessons|problems
Setelah ditarik, dokumen JPS ditautkan ke JID asli sehingga 'Terbitkan' MEMPERBARUI soal yang sama."""
import os
import re

import studio_core as C
from studio_core import StudioError
from studio_publish import JudgelsError


def _lang():
    return C.load_settings().get("language", "id-ID")


def _files(d):
    rows = d.get("data", d) if isinstance(d, dict) else d
    if isinstance(rows, dict):
        rows = rows.get("page", [])
    return [f["name"] if isinstance(f, dict) else f for f in (rows or [])]


def _page(d):
    data = d.get("data", {})
    if isinstance(data, dict):
        return data.get("page", []), data.get("totalCount", 0)
    return data, len(data)


# ---------------------------------------------------------------- daftar di server
def list_remote(c, kind, term="", page=1):
    if kind == "course":
        rows = c.get("/v2/courses").get("data", [])
        if term:
            rows = [r for r in rows if term.lower() in (r.get("name", "") + r.get("slug", "")).lower()]
        return [{"jid": r["jid"], "slug": r["slug"], "title": r.get("name"), "note": C.strip_html(r.get("description", ""))[:90]} for r in rows], len(rows)
    path = "/v4/problems" if kind == "problem" else "/v4/lessons"
    rows, total = _page(c.get(path, term=term, page=page))
    out = []
    for r in rows:
        out.append({"jid": r["jid"], "slug": r["slug"], "type": r.get("type", "LESSON" if kind == "lesson" else None),
                    "note": (r.get("additionalNote") or "")[:90], "title": None})
    return out, total


# ---------------------------------------------------------------- pencarian entri lokal yang sudah tertaut
def find_local(kind, jid, url):
    if kind == "problem":
        for p in C.list_projects():
            r = p.get("judgels") or {}
            if r.get("jid") == jid and r.get("url") == url:
                return p
        return None
    for d in C.list_docs(kind):
        r = d.get("remote") or {}
        if r.get("jid") == jid and r.get("url") == url:
            return d
    return None


def _download_media(c, base_path, names, owner, skip=lambda n: False):
    d = C.media_dir(owner)
    d.mkdir(parents=True, exist_ok=True)
    saved = []
    for n in names:
        if skip(n):
            continue
        r = c._req("GET", "%s/%s" % (base_path, n))
        (d / C.safe_filename(n)).write_bytes(r.content)
        saved.append(n)
    return saved


def _statement(c, kind_path, jid, lang):
    try:
        return c.get("%s/%s/statement" % (kind_path, jid), language=lang)
    except JudgelsError:
        return c.get("%s/%s/statement" % (kind_path, jid))


# ---------------------------------------------------------------- materi
def pull_lesson(job, c, slug=None, jid=None):
    lang = _lang()
    les = c.get("/v4/lessons/slug/%s" % slug) if slug else c.get("/v4/lessons/%s" % jid)
    jid, slug = les["jid"], les["slug"]
    st = _statement(c, "/v4/lessons", jid, lang)
    doc = find_local("lesson", jid, c.base)
    if not doc:
        doc = C.create_doc("lesson", (st.get("title") or slug)[:120] if len(st.get("title") or slug) >= 2 else slug)
    html, _ = C.from_judgels_html(st.get("text", ""), doc["id"])
    _download_media(c, "/v4/lessons/%s/statement/media" % jid, _files(c.get("/v4/lessons/%s/statement/media" % jid)), doc["id"])
    doc["title"], doc["data"] = (st.get("title") or doc["title"])[:120], {"html": html}
    C.save_doc(doc)
    doc["remote"] = {"jid": jid, "slug": slug, "url": c.base, "at": doc["updated_at"]}
    doc["pulled"] = True
    C.save_doc(doc, touch=False)
    job.say("Materi '%s' ditarik." % doc["title"], "ok")
    return doc["id"]


# ---------------------------------------------------------------- soal
def _item_to_local(it, n):
    cfg = it.get("config") or {}
    t = it.get("type")
    out = {"id": "i%s%d" % (C.secrets.token_hex(2), n), "type": t, "html": cfg.get("statement", ""), "meta": it.get("meta") or "",
           "score": cfg.get("score", 0), "penalty": cfg.get("penalty", 0)}
    if t == "MULTIPLE_CHOICE":
        out["choices"] = [{"alias": ch.get("alias") or chr(97 + i), "html": ch.get("content", ""), "correct": bool(ch.get("isCorrect"))}
                          for i, ch in enumerate(cfg.get("choices", []))]
    elif t == "SHORT_ANSWER":
        out["answers"], out["ignore_case"] = [], True
        out["regex"] = cfg.get("gradingRegex") or ""
        out["input_regex"] = cfg.get("inputValidationRegex") or ""
    return out


def _detect_type(c, jid, lang):
    """PROGRAMMING atau BUNDLE bila field type tidak tersedia: soal bundle punya daftar butir."""
    try:
        return "BUNDLE" if c.get("/v4/problems/%s/items" % jid, language=lang).get("data") else "PROGRAMMING"
    except JudgelsError:
        return "PROGRAMMING"


def pull_problem(job, c, slug=None, jid=None, type_hint=None):
    lang = _lang()
    prob = c.get("/v4/problems/slug/%s" % slug) if slug else c.get("/v4/problems/%s" % jid)
    jid, slug = prob["jid"], prob["slug"]
    typ = prob.get("type") or type_hint or _detect_type(c, jid, lang)
    st = _statement(c, "/v4/problems", jid, lang)
    title = (st.get("title") or slug).strip()
    if len(title) < 3:
        title = slug
    media = _files(c.get("/v4/problems/%s/statement/media" % jid))
    editorial = None
    try:
        if c.get("/v4/problems/%s/editorial/exists" % jid):
            editorial = c.get("/v4/problems/%s/editorial" % jid, language=lang)
    except JudgelsError:
        editorial = None

    if typ == "BUNDLE":
        doc = find_local("quiz", jid, c.base) or C.create_doc("quiz", title)
        items = c.get("/v4/problems/%s/items" % jid, language=lang).get("data", [])
        intro, _ = C.from_judgels_html(st.get("text", ""), doc["id"])
        ed_html = ""
        if editorial:
            ed_html, _ = C.from_judgels_html(editorial.get("text", ""), doc["id"])
        _download_media(c, "/v4/problems/%s/statement/media" % jid, media, doc["id"])
        if editorial:
            try:
                _download_media(c, "/v4/problems/%s/editorial/media" % jid, _files(c.get("/v4/problems/%s/editorial/media" % jid)), doc["id"])
            except JudgelsError:
                pass
        local_items = []
        for n, it in enumerate(items, 1):
            li = _item_to_local(it, n)
            li["html"], _ = C.from_judgels_html(li["html"], doc["id"])
            for ch in li.get("choices", []):
                ch["html"], _ = C.from_judgels_html(ch["html"], doc["id"])
            local_items.append(li)
        doc["title"], doc["data"] = title[:120], {"intro": intro, "items": local_items, "editorial": ed_html}
        C.save_doc(doc)
        doc["remote"] = {"jid": jid, "slug": slug, "url": c.base, "at": doc["updated_at"]}
        doc["pulled"] = True
        C.save_doc(doc, touch=False)
        job.say("Kuis '%s' ditarik (%d butir)." % (doc["title"], len(local_items)), "ok")
        return "quiz", doc["id"]

    # ---- programming
    cfgd = c.get("/v4/problems/%s/grading/config" % jid)
    engine, cfg = cfgd.get("engine"), cfgd.get("config") or {}
    if engine not in C.ENGINES:
        raise StudioError("Soal '%s' memakai engine '%s' yang belum didukung JPS (hanya Batch dan Batch with Subtasks)." % (slug, engine))
    p = find_local("problem", jid, c.base)
    if not p:
        p = C.create_project(title, language=lang if lang in C.LANGS else "id-ID", engine=engine,
                             time_limit_ms=min(max(int(cfg.get("timeLimit", 2000)), 100), 30000),
                             memory_limit_mb=min(max(int(cfg.get("memoryLimit", 262144)) // 1024, 16), 2048))
    pid = p["id"]
    skel_names = [n for n in media if n.lower().startswith("skeleton.")]
    _download_media(c, "/v4/problems/%s/statement/media" % jid, media, pid, skip=lambda n: n in skel_names)
    skeletons = {}
    ext_to_lang = {v[1]: k for k, v in C.SK_LANGS.items()}
    for n in skel_names:
        lg = ext_to_lang.get(n.rsplit(".", 1)[-1].lower())
        if lg:
            skeletons[lg] = c._req("GET", "/v4/problems/%s/statement/media/%s" % (jid, n)).content.decode("utf-8", "replace")
    html, _ = C.from_judgels_html(st.get("text", ""), pid)
    ed_html = ""
    if editorial:
        ed_html, _ = C.from_judgels_html(editorial.get("text", ""), pid)
        try:
            _download_media(c, "/v4/problems/%s/editorial/media" % jid, _files(c.get("/v4/problems/%s/editorial/media" % jid)), pid)
        except JudgelsError:
            pass
    # test data: unduh hanya file yang dipakai config
    tc = C.PROJECTS_DIR / pid / "tc"
    import shutil
    shutil.rmtree(tc, ignore_errors=True)
    tc.mkdir(parents=True)
    need, cases = [], []
    for g in cfg.get("testData", []):
        for t in g.get("testCases", []):
            for f in (t["input"], t["output"]):
                if f not in need:
                    need.append(f)
            cases.append({"name": os.path.splitext(t["input"])[0], "group": g["id"] if g["id"] != -1 else 1, "kind": "impor",
                          "status": "OK", "error": "", "time_ms": 0, "in_bytes": 0, "out_bytes": 0})
    for f in need:
        (tc / C.safe_filename(f)).write_bytes(c._req("GET", "/v4/problems/%s/grading/test-data/%s" % (jid, f)).content)
    for cs, (g, t) in zip(cases, [(g, t) for g in cfg.get("testData", []) for t in g.get("testCases", [])]):
        cs["in_bytes"] = (tc / C.safe_filename(t["input"])).stat().st_size
        cs["out_bytes"] = (tc / C.safe_filename(t["output"])).stat().st_size
    p = C.load_project(pid)
    p.update(title=title[:120], statement_mode="editor", statement_html=html, editorial_html=ed_html, skeletons=skeletons,
             engine=engine, time_limit_ms=int(cfg.get("timeLimit", 2000)), memory_limit_kb=int(cfg.get("memoryLimit", 262144)),
             tests_config=cfg, pulled=True,
             generated={"at": C.now_iso(), "cases": cases, "failed": 0, "seed": 0, "engine": engine, "imported": True})
    if engine == "BatchWithSubtasks":
        p["plan"]["groups"] = [{"points": pt, "overrides": {}, "random": 1, "min": False, "max": False, "manual": []}
                               for pt in cfg.get("subtaskPoints", [100])]
    C.save_project(p)
    p = C.load_project(pid)
    p["judgels"] = {"jid": jid, "slug": slug, "url": c.base, "link": "%s/admin/problems/%s" % (c.base, slug), "at": p["updated_at"],
                    "test_cases": len(cases), "engine": engine, "skeletons": sorted(skel_names)}
    C.save_project(p, touch=False)
    job.say("Soal '%s' ditarik (%d test case%s)." % (p["title"], len(cases), ", ada kode awal" if skeletons else ""), "ok")
    return "problem", pid


# ---------------------------------------------------------------- course
def pull_course(job, c, slug=None, jid=None):
    crs = c.get("/v2/courses/slug/%s" % slug) if slug else next(x for x in c.get("/v2/courses")["data"] if x["jid"] == jid)
    jid, slug = crs["jid"], crs["slug"]
    doc = find_local("course", jid, c.base)
    if not doc:
        try:
            doc = C.create_doc("course", crs["name"][:120], slug=None)
        except StudioError:
            doc = C.create_doc("course", slug)
    cache = {}
    chapters = []
    cr = c.get("/v2/courses/%s/chapters" % jid)
    for ch in sorted(cr.get("data", []), key=lambda x: x["alias"]):
        info = (cr.get("chaptersMap") or {}).get(ch["chapterJid"]) or {}
        job.say("Chapter %s: %s" % (ch["alias"], info.get("name", "")))
        entries = []
        les = c.get("/v2/chapters/%s/lessons" % ch["chapterJid"])
        prb = c.get("/v2/chapters/%s/problems" % ch["chapterJid"])
        mixed = [(e["alias"], "lesson", e["lessonJid"], (les.get("lessonsMap") or {}).get(e["lessonJid"], {}).get("slug")) for e in les.get("data", [])]
        mixed += [(e["alias"], "problem", e["problemJid"], (prb.get("problemsMap") or {}).get(e["problemJid"], {}).get("slug")) for e in prb.get("data", [])]
        hints = {e["problemJid"]: e.get("type") for e in prb.get("data", [])}
        for alias, kind, ej, eslug in sorted(mixed, key=lambda x: (len(x[0]), x[0])):
            if ej not in cache:
                cache[ej] = pull_lesson(job, c, slug=eslug) if kind == "lesson" else pull_problem(job, c, slug=eslug, type_hint=hints.get(ej))
            res = cache[ej]
            k, ref = ("lesson", res) if kind == "lesson" else res
            entries.append({"kind": k, "ref": ref})
        old = next((x for x in doc["data"]["chapters"] if x.get("remote_jid") == ch["chapterJid"]), None)
        chapters.append({"id": (old or {}).get("id") or C.secrets.token_hex(3), "name": info.get("name", ch["alias"]),
                         "entries": entries, "remote_jid": ch["chapterJid"], "remote_url": c.base})
    doc["title"] = crs["name"][:120]
    doc["data"] = {"description": C.from_judgels_html(crs.get("description", ""), doc["id"])[0], "chapters": chapters}
    C.save_doc(doc)
    doc["remote"] = {"jid": jid, "slug": slug, "url": c.base, "at": doc["updated_at"], "link": "%s/courses/%s" % (c.base, slug)}
    doc["pulled"] = True
    C.save_doc(doc, touch=False)
    job.say("Course '%s' ditarik (%d chapter)." % (doc["title"], len(chapters)), "ok")
    return doc["id"]


def pull_many(job, c, selection):
    """selection: [{kind: problem|lesson|course, slug}]"""
    done, failed = [], 0
    for i, s in enumerate(selection):
        try:
            if s["kind"] == "course":
                pull_course(job, c, slug=s["slug"])
            elif s["kind"] == "lesson":
                pull_lesson(job, c, slug=s["slug"])
            else:
                pull_problem(job, c, slug=s["slug"], type_hint=s.get("type"))
            done.append(s["slug"])
        except StudioError as e:
            failed += 1
            job.say("%s %s gagal: %s" % (s["kind"], s["slug"], str(e)[:220]), "error")
        job.progress = (i + 1) / len(selection)
    job.say("Selesai: %d berhasil, %d gagal." % (len(done), failed), "ok" if not failed else "warn")
    job.result = {"done": done, "failed": failed}
    if failed and not done:
        job.state = "error"
