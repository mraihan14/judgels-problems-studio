#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Judgels Problem Studio v2 - entry point + route.

Jalankan:  python3 app.py     lalu buka  http://localhost:5050
Modul: studio_core (format/generator/runner/dokumen), studio_publish (kirim ke Judgels),
       studio_monitor (monitor kontes), studio_examples (data contoh)."""
import argparse
import re
import secrets
import time
from flask import (Flask, Response, abort, jsonify, redirect, render_template, request, send_file, url_for)

import studio_core as C
from studio_core import *  # noqa: F401,F403  (route v1 memakai banyak nama dari core)
import studio_publish as P
import studio_monitor as M
import studio_examples as X
import studio_pull as PL
import studio_transfer as T
import studio_notation as NT
import studio_purge as PG

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 120 * 1024 * 1024
app.config["TEMPLATES_AUTO_RELOAD"] = True
# ----------------------------------------------------------------------------


def project_status(p):
    fmt, e1 = normalize_format(p["format"])
    plan_errs = normalize_plan(p["plan"], fmt, p["engine"])[1] if not e1 else ["format"]
    gen = p.get("generated") or {}
    gen_ok = bool(gen.get("cases")) and not gen.get("failed") and gen.get("engine") == p["engine"]
    return {
        "pdf": ((PROJECTS_DIR / p["id"] / "statement.pdf").exists() if p.get("statement_mode") == "pdf" else bool(strip_html(p.get("statement_html")))),
        "format": not e1,
        "plan": not plan_errs,
        "solution": bool(p.get("solution")),
        "generated": gen_ok,
        "imported": bool(p.get("judgels")),
        "n_cases": len(gen.get("cases", [])),
    }


def page(pid, tpl, **extra):
    p = load_project(pid)
    return render_template(tpl, p=p, st=project_status(p), **extra)


@app.route("/p/<pid>")
def overview(pid):
    return page(pid, "overview.html")


@app.route("/p/<pid>/format")
def format_page(pid):
    p = load_project(pid)
    return render_template("format.html", p=p, st=project_status(p),
                           data={"format": p["format"], "pid": pid, "notation": NT.format_to_notation(p["format"]), "gens": GENS})


@app.route("/api/p/<pid>/format/parse", methods=["POST"])
def api_format_parse(pid):
    load_project(pid)
    draft, errs, notes = NT.parse_notation((request.get_json(force=True, silent=True) or {}).get("text", ""))
    return jsonify({"ok": not errs, "draft": draft, "errors": errs, "notes": notes})


@app.route("/api/generator/test", methods=["POST"])
def api_generator_test():
    code = (request.get_json(force=True, silent=True) or {}).get("code", "")
    if "def gen" not in code:
        return jerr("Kode harus mendefinisikan  def gen(rng, n, lo, hi, vars)")
    try:
        return jsonify({"ok": True, "sample": test_custom_generator(code)})
    except GenError as e:
        return jerr(str(e))


@app.route("/p/<pid>/cases")
def cases_page(pid):
    p = load_project(pid)
    fmt, e = normalize_format(p["format"])
    vars_ = [{"name": n, "min": lo, "max": hi, "kind": k} for n, lo, hi, k in format_vars(fmt)] if not e else []
    plan = dict(p["plan"])
    plan["samples"] = "\n---\n".join(s.strip("\n") for s in plan["samples"])
    plan["groups"] = [dict(g, manual="\n---\n".join(m.strip("\n") for m in g["manual"])) for g in plan["groups"]]
    return render_template("cases.html", p=p, st=project_status(p), format_errors=e,
                           data={"pid": pid, "engine": p["engine"], "plan": plan, "vars": vars_})


@app.route("/p/<pid>/solution")
def solution_page(pid):
    p = load_project(pid)
    code = ""
    if p.get("solution"):
        f = PROJECTS_DIR / pid / "solution" / p["solution"]["filename"]
        code = f.read_text("utf-8", "replace")[:20000] if f.exists() else ""
    return render_template("solution.html", p=p, st=project_status(p), code=code, data={"pid": pid})


@app.route("/p/<pid>/generate")
def generate_page(pid):
    p = load_project(pid)
    return render_template("generate.html", p=p, st=project_status(p), problems=check_ready_to_generate(p),
                           warnings=plan_warnings(p), data={"pid": pid})


@app.route("/p/<pid>/pdf")
def serve_pdf(pid):
    return send_file(proj_dir(pid) / "statement.pdf", mimetype="application/pdf")


@app.route("/p/<pid>/tc/<name>")
def serve_tc(pid, name):
    if not re.fullmatch(r"tc_[A-Za-z0-9]+_\d+\.(in|out)", name):
        abort(404)
    f = proj_dir(pid) / "tc" / name
    if not f.exists():
        abort(404)
    data = f.read_bytes()
    note = b""
    if len(data) > 200_000:
        data, note = data[:200_000], b"\n... (dipotong, total %d byte; unduh zip untuk file lengkap)\n" % f.stat().st_size
    return Response(data + note, mimetype="text/plain; charset=utf-8")


@app.route("/p/<pid>/testdata.zip")
def dl_testdata(pid):
    p = load_project(pid)
    return Response(build_testdata_zip(p), mimetype="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="%s-testdata.zip"' % p["slug"]})


@app.route("/p/<pid>/tcframe.zip")
def dl_tcframe(pid):
    p = load_project(pid)
    if not normalize_format(p["format"])[1]:
        return Response(build_tcframe_zip(p), mimetype="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="%s-tcframe.zip"' % p["slug"]})
    abort(400)


# ---- API (JSON) ------------------------------------------------------------
def jerr(msgs, code=400):
    return jsonify({"ok": False, "errors": msgs if isinstance(msgs, list) else [msgs]}), code


@app.route("/api/p/<pid>/format", methods=["POST"])
def api_format(pid):
    p = load_project(pid)
    fmt, errs = normalize_format(request.get_json(force=True, silent=True) or {})
    if errs:
        return jerr(errs)
    # perubahan format dapat membuat rencana lama tidak valid -> bersihkan override yang variabelnya hilang
    names = {n for n, *_ in format_vars(fmt)}
    for g in p["plan"]["groups"]:
        g["overrides"] = {k: v for k, v in g["overrides"].items() if k in names}
    p["format"] = fmt
    p["generated"] = p.get("generated")
    save_project(p)
    plan_errs = normalize_plan(p["plan"], fmt, p["engine"])[1]
    return jsonify({"ok": True, "format": fmt, "warnings": ["Rencana test case perlu disesuaikan: " + e for e in plan_errs[:3]]})


@app.route("/api/p/<pid>/preview")
def api_preview(pid):
    p = load_project(pid)
    fmt, errs = normalize_format(p["format"])
    if errs:
        return jerr(errs)
    mode = request.args.get("mode", "random")
    if mode not in ("min", "max", "random"):
        return jerr("mode salah")
    g = int(request.args.get("group", "1") or 1)
    groups = p["plan"]["groups"]
    ov = groups[min(max(g, 1), len(groups)) - 1]["overrides"] if p["engine"] != "Batch" else {}
    try:
        text = generate_input(fmt, mode, random.Random(secrets.token_hex(4)), ov)
    except GenError as e:
        return jerr(str(e))
    return jsonify({"ok": True, "text": text if len(text) < 4000 else text[:4000] + "...(dipotong)\n"})


@app.route("/api/p/<pid>/plan", methods=["POST"])
def api_plan(pid):
    p = load_project(pid)
    fmt, e = normalize_format(p["format"])
    if e:
        return jerr(["Perbaiki format input dulu: " + e[0]])
    plan, errs = normalize_plan(request.get_json(force=True, silent=True) or {}, fmt, p["engine"])
    if errs:
        return jerr(errs)
    p["plan"] = plan
    save_project(p)
    return jsonify({"ok": True, "total": len(build_cases(p)), "warnings": plan_warnings(p)})


@app.route("/api/p/<pid>/engine", methods=["POST"])
def api_engine(pid):
    p = load_project(pid)
    eng = (request.get_json(force=True, silent=True) or {}).get("engine")
    if eng not in ENGINES:
        return jerr("engine tidak valid")
    if eng != p["engine"]:
        p["engine"] = eng
        d = default_plan(eng)
        if eng == "Batch":
            p["plan"]["groups"] = [dict(p["plan"]["groups"][0], overrides={}, points=100)]
        elif len(p["plan"]["groups"]) < 2:
            p["plan"]["groups"] = d["groups"]
        save_project(p)
    return jsonify({"ok": True})


@app.route("/api/p/<pid>/meta", methods=["POST"])
def api_meta(pid):
    p = load_project(pid)
    d = request.get_json(force=True, silent=True) or {}
    errs = []
    title = str(d.get("title", p["title"])).strip()
    if not (3 <= len(title) <= 120):
        errs.append("Judul harus 3-120 karakter.")
    try:
        tl, ml = int(d["time_limit_ms"]), int(d["memory_limit_mb"])
        if not (100 <= tl <= 30000 and 16 <= ml <= 2048):
            errs.append("Time limit 100-30000 ms dan memory limit 16-2048 MB.")
    except (KeyError, ValueError, TypeError):
        errs.append("Time/memory limit harus angka.")
    if d.get("language") not in LANGS:
        errs.append("Bahasa tidak valid.")
    if errs:
        return jerr(errs)
    p.update(title=title, time_limit_ms=tl, memory_limit_kb=ml * 1024, language=d["language"])
    save_project(p)
    return jsonify({"ok": True})


@app.route("/api/p/<pid>/pdf", methods=["POST"])
def api_pdf(pid):
    p = load_project(pid)
    f = request.files.get("pdf")
    if not f or f.stream.read(5) != b"%PDF-":
        return jerr("File harus PDF.")
    f.stream.seek(0)
    f.save(PROJECTS_DIR / pid / "statement.pdf")
    p["pdf_name"] = safe_filename(f.filename)
    save_project(p)
    return jsonify({"ok": True})


@app.route("/api/p/<pid>/solution", methods=["POST"])
def api_solution(pid):
    p = load_project(pid)
    f = request.files.get("file")
    if not f or not f.filename:
        return jerr("Pilih file solusi.")
    name = safe_filename(f.filename)
    ext = os.path.splitext(name)[1].lower()
    if ext not in SOL_EXT:
        return jerr("Ekstensi %s tidak didukung. Gunakan: %s" % (ext or "(kosong)", ", ".join(sorted(SOL_EXT))))
    d = PROJECTS_DIR / pid / "solution"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    f.save(d / name)
    p["solution"] = {"filename": name, "lang": SOL_EXT[ext], "uploaded_at": now_iso()}
    save_project(p)
    return jsonify({"ok": True, "solution": p["solution"]})


@app.route("/api/p/<pid>/compile", methods=["POST"])
def api_compile(pid):
    p = load_project(pid)
    if not p.get("solution"):
        return jerr("Belum ada solusi.")
    try:
        _, log = prepare_solution(PROJECTS_DIR / pid, p["solution"])
    except RunnerError as e:
        return jerr(str(e))
    return jsonify({"ok": True, "log": log})


@app.route("/api/p/<pid>/generate", methods=["POST"])
def api_generate(pid):
    p = load_project(pid)
    problems = check_ready_to_generate(p)
    if problems:
        return jerr(problems)
    return jsonify({"ok": True, "job": start_job("generate", pid, generate_all).id})


@app.route("/api/job/<jid>")
def api_job(jid):
    j = JOBS.get(jid)
    if not j:
        abort(404)
    return jsonify(j.to_json(int(request.args.get("since", 0))))


@app.route("/api/p/<pid>/delete", methods=["POST"])
def api_delete(pid):
    proj_dir(pid)
    shutil.rmtree(PROJECTS_DIR / pid, ignore_errors=True)
    shutil.rmtree(MEDIA_DIR / pid, ignore_errors=True)
    return jsonify({"ok": True})



# ============================================================================
# v2: shell, dokumen, editor, publish, monitor, contoh
# ============================================================================
@app.context_processor
def inject():
    return {"ENGINES": ENGINES, "LANGS": LANGS, "conn": {"ok": bool(P.SESSION["password"]), "url": P.SESSION["url"],
            "user": P.SESSION["username"]}, "KIND_LABEL": KIND_LABEL}


def _counts():
    return {"course": len(list_docs("course")), "lesson": len(list_docs("lesson")), "quiz": len(list_docs("quiz")),
            "problem": len(list_projects())}


@app.route("/")
def index():
    ex = any(d.get("example") for d in list_docs()) or any(p.get("example") for p in list_projects())
    return render_template("home.html", counts=_counts(), example_exists=ex, settings=load_settings(),
                           recent=sorted(list_docs() , key=lambda d: d["updated_at"], reverse=True)[:6])


@app.route("/settings")
def settings_page():
    return render_template("settings.html", settings=load_settings())


@app.route("/api/settings", methods=["POST"])
def api_settings():
    d = request.get_json(force=True, silent=True) or {}
    url, user, pw = (d.get("url") or "").strip(), (d.get("username") or "").strip(), d.get("password") or ""
    lang = d.get("language") if d.get("language") in LANGS else "id-ID"
    if not url or not user or not pw:
        return jerr("URL, username, dan password wajib diisi.")
    try:
        c = P.JudgelsClient(url)
        c.login(user, pw)
    except StudioError as e:
        return jerr(str(e))
    P.SESSION.update(url=c.base, username=user, password=pw)
    _client_cache.update(c=None, t=0)  # koneksi Monitor harus mengikuti server/akun yang baru
    save_settings({"url": c.base, "username": user, "language": lang})  # password TIDAK disimpan
    return jsonify({"ok": True, "url": c.base})


@app.route("/api/settings/disconnect", methods=["POST"])
def api_disconnect():
    P.SESSION.update(password="")
    _client_cache.update(c=None, t=0)
    return jsonify({"ok": True})


# ---- daftar & halaman dokumen ---------------------------------------------
def _entry_catalog():
    return {"lesson": [{"id": d["id"], "title": d["title"]} for d in list_docs("lesson")],
            "quiz": [{"id": d["id"], "title": d["title"]} for d in list_docs("quiz")],
            "problem": [{"id": p["id"], "title": p["title"]} for p in list_projects()]}


@app.route("/courses")
def courses_page():
    return render_template("doclist.html", kind="course", docs=list_docs("course"), title="Course")


@app.route("/lessons")
def lessons_page():
    return render_template("doclist.html", kind="lesson", docs=list_docs("lesson"), title="Materi")


@app.route("/quizzes")
def quizzes_page():
    return render_template("doclist.html", kind="quiz", docs=list_docs("quiz"), title="Kuis")


@app.route("/problems")
def problems_page():
    ps = list_projects()
    return render_template("problems.html", projects=ps, st={p["id"]: project_status(p) for p in ps})


def _entry_info(kind, ref):
    """Judul, status terbit, dan masalah (bila ada) untuk satu entri course."""
    title = doc_or_project_title(kind, ref)
    if title is None:
        return {"title": None, "published": False, "issue": "Entri ini sudah dihapus dari Studio."}
    if kind == "problem":
        p = load_project(ref)
        st = project_status(p)
        issue = None if st["generated"] else ("Test case belum di-generate" if st["solution"] else "Belum ada solusi / test case")
        if not issue and not st["pdf"]:
            issue = "Teks soal masih kosong"
        return {"title": title, "published": bool(p.get("judgels")), "issue": issue}
    d = load_doc(ref)
    issue = None
    if kind == "quiz":
        errs = P.validate_quiz(d)
        issue = errs[0] if errs else None
    elif not strip_html(d["data"].get("html")) and "<img" not in d["data"].get("html", ""):
        issue = "Materi masih kosong"
    return {"title": title, "published": bool(d.get("remote")), "issue": issue}


def _course_info(d):
    return {e["ref"]: _entry_info(e["kind"], e["ref"]) for ch in d["data"]["chapters"] for e in ch["entries"]}


@app.route("/courses/<did>")
def course_editor(did):
    d = load_doc(did, "course")
    return render_template("course.html", doc=d, data={"doc": d, "catalog": _entry_catalog(), "info": _course_info(d)})


@app.route("/api/courses/<did>/info")
def api_course_info(did):
    return jsonify({"ok": True, "info": _course_info(load_doc(did, "course")), "catalog": _entry_catalog()})


@app.route("/lessons/<did>")
def lesson_editor(did):
    d = load_doc(did, "lesson")
    return render_template("lesson.html", doc=d, data={"doc": d})


@app.route("/quizzes/<did>")
def quiz_editor(did):
    d = load_doc(did, "quiz")
    return render_template("quiz.html", doc=d, data={"doc": d, "errors": P.validate_quiz(d)})


@app.route("/monitor")
def monitor_page():
    return render_template("monitor.html")


# ---- API dokumen ------------------------------------------------------------
def _clean_doc_data(kind, data, old):
    """Sanitasi ringan: hanya kunci & tipe yang dikenal (editor mengirim seluruh data tiap autosave)."""
    if kind == "lesson":
        return {"html": str(data.get("html", ""))}
    if kind == "quiz":
        items = []
        for it in data.get("items", []):
            if it.get("type") not in ("STATEMENT", "MULTIPLE_CHOICE", "SHORT_ANSWER", "ESSAY"):
                continue
            n = {"id": str(it.get("id") or secrets.token_hex(4)), "type": it["type"], "html": str(it.get("html", "")),
                 "score": it.get("score", 1), "penalty": it.get("penalty", 0), "meta": str(it.get("meta", ""))}
            if it["type"] == "MULTIPLE_CHOICE":
                n["choices"] = [{"alias": chr(97 + i), "html": str(c.get("html", "")), "correct": bool(c.get("correct"))}
                                for i, c in enumerate(it.get("choices", [])[:10])]
            if it["type"] == "SHORT_ANSWER":
                n["answers"] = [str(a) for a in it.get("answers", [])][:30]
                n["regex"] = str(it.get("regex", ""))
                n["input_regex"] = str(it.get("input_regex", ""))
                n["ignore_case"] = bool(it.get("ignore_case", True))
            items.append(n)
        return {"intro": str(data.get("intro", "")), "items": items, "editorial": str(data.get("editorial", ""))}
    chapters = []
    for ch in data.get("chapters", []):
        chapters.append({"id": str(ch.get("id") or secrets.token_hex(4)), "name": str(ch.get("name", ""))[:120],
                         "remote_jid": ch.get("remote_jid"), "remote_url": ch.get("remote_url"),
                         "entries": [{"kind": e["kind"], "ref": e["ref"]} for e in ch.get("entries", [])
                                     if e.get("kind") in ("lesson", "quiz", "problem") and e.get("ref")]})
    return {"description": str(data.get("description", "")), "chapters": chapters}


@app.route("/api/docs", methods=["POST"])
def api_docs_create():
    d = request.get_json(force=True, silent=True) or {}
    try:
        doc = create_doc(d.get("kind"), d.get("title"), d.get("slug") or None)
    except StudioError as e:
        return jerr(str(e))
    return jsonify({"ok": True, "doc": doc, "url": url_for({"lesson": "lesson_editor", "quiz": "quiz_editor", "course": "course_editor"}[doc["kind"]], did=doc["id"])})


@app.route("/api/docs/<did>", methods=["PUT", "DELETE"])
def api_doc(did):
    doc = load_doc(did)
    if request.method == "DELETE":
        delete_doc(did)
        return jsonify({"ok": True})
    d = request.get_json(force=True, silent=True) or {}
    if "title" in d:
        t = str(d["title"]).strip()
        if not (2 <= len(t) <= 120):
            return jerr("Judul harus 2-120 karakter.")
        doc["title"] = t
    if "data" in d:
        doc["data"] = _clean_doc_data(doc["kind"], d["data"], doc["data"])
    save_doc(doc)
    return jsonify({"ok": True, "updated_at": doc["updated_at"], "errors": P.validate_quiz(doc) if doc["kind"] == "quiz" else []})


@app.route("/api/projects", methods=["POST"])
def api_projects_create():
    f = request.form if request.form else (request.get_json(force=True, silent=True) or {})
    try:
        p = create_project(f.get("title"), f.get("language", "id-ID"), f.get("engine", "Batch"),
                           f.get("time_limit_ms", 2000), f.get("memory_limit_mb", 256),
                           request.files.get("pdf"), request.files["pdf"].filename if request.files.get("pdf") else None)
    except (StudioError, ValueError) as e:
        return jerr(str(e))
    return jsonify({"ok": True, "id": p["id"], "url": url_for("overview", pid=p["id"])})


# ---- editor statement/ulasan soal programming ------------------------------
@app.route("/problems/new")
def new_problem_page():
    return render_template("new_problem.html")


@app.route("/p/<pid>/statement")
def statement_page(pid):
    return page(pid, "statement.html", data={"pid": pid, "owner": pid})


@app.route("/p/<pid>/editorial")
def editorial_page(pid):
    return page(pid, "editorial.html", data={"pid": pid, "owner": pid})


@app.route("/api/p/<pid>/statement", methods=["POST"])
def api_statement(pid):
    p = load_project(pid)
    d = request.get_json(force=True, silent=True) or {}
    if d.get("mode") in ("editor", "pdf"):
        p["statement_mode"] = d["mode"]
    if "html" in d:
        p["statement_html"] = str(d["html"])
    if "editorial" in d:
        p["editorial_html"] = str(d["editorial"])
    save_project(p)
    return jsonify({"ok": True})


@app.route("/p/<pid>/publish")
def import_page(pid):
    return page(pid, "publish.html", data={"pid": pid})


# ---- media -------------------------------------------------------------------
@app.route("/api/media/<owner>", methods=["POST"])
def api_media(owner):
    f = request.files.get("file")
    if not f or not f.filename:
        return jerr("Tidak ada file.")
    try:
        name = save_media(owner, f)
    except StudioError as e:
        return jerr(str(e))
    return jsonify({"ok": True, "location": "/media/%s/%s" % (owner, name), "name": name})


@app.route("/media/<owner>/<path:name>")
def serve_media(owner, name):
    f = (media_dir(owner) / safe_filename(name))
    if not f.exists():
        abort(404)
    return send_file(f)


# ---- publish ---------------------------------------------------------------------
@app.route("/api/publish/<kind>/<did>", methods=["POST"])
def api_publish(kind, did):
    force = bool((request.get_json(silent=True) or {}).get("force"))
    if kind not in ("problem", "lesson", "quiz", "course"):
        abort(404)
    if kind == "problem":
        load_project(did)
    else:
        load_doc(did, kind)
    if not P.SESSION["password"]:
        return jerr("Belum terhubung ke Judgels. Buka Pengaturan dulu.")

    def run(job):
        c = P.connect()
        if kind == "problem":
            p = load_project(did)
            jid = P.publish_project(job, c, p)
            job.result = {"link": load_project(did)["judgels"]["link"], "jid": jid}
        elif kind == "lesson":
            doc = load_doc(did, "lesson")
            slug = P.publish_lesson(job, c, doc)
            job.result = {"slug": slug}
            job.say("SELESAI. Materi ada di Admin > Lessons (slug %s). Masukkan ke chapter lewat Course." % slug, "ok")
        elif kind == "quiz":
            doc = load_doc(did, "quiz")
            slug = P.publish_quiz(job, c, doc)
            job.result = {"slug": slug}
            job.say("SELESAI. Kuis ada di Admin > Problems (slug %s)." % slug, "ok")
        else:
            P.publish_course(job, c, load_doc(did, "course"), force=force)

    return jsonify({"ok": True, "job": start_job("publish", did, run).id})


# ---- monitor -----------------------------------------------------------------------
_client_cache = {"c": None, "t": 0}


def _client():
    if not P.SESSION["password"]:
        raise StudioError("Belum terhubung ke Judgels. Buka Pengaturan dulu.")
    if not _client_cache["c"] or time.time() - _client_cache["t"] > 600:
        _client_cache.update(c=P.connect(), t=time.time())
    return _client_cache["c"]


def _monitor_call(fn):
    try:
        try:
            return jsonify({"ok": True, **fn(_client())})
        except P.JudgelsError as e:
            if "HTTP 401" in str(e):
                _client_cache["c"] = None
                return jsonify({"ok": True, **fn(_client())})
            raise
    except StudioError as e:
        return jerr(str(e))


@app.route("/api/monitor/contests")
def api_monitor_contests():
    active = request.args.get("active", "1") == "1"
    return _monitor_call(lambda c: {"contests": M.list_contests(c, active)})


@app.route("/api/monitor/<cjid>")
def api_monitor_overview(cjid):
    if not re.fullmatch(r"[A-Za-z0-9]+", cjid):
        abort(404)
    return _monitor_call(lambda c: {"data": M.overview(c, cjid)})


@app.route("/api/monitor/<cjid>/grade", methods=["POST"])
def api_monitor_grade(cjid):
    d = request.get_json(force=True, silent=True) or {}
    try:
        M.set_grade(cjid, d["userJid"], d["itemJid"], d.get("score"))
    except (KeyError, ValueError):
        return jerr("Data nilai tidak valid.")
    return jsonify({"ok": True})


@app.route("/api/monitor/<cjid>/scoreboard.csv")
def api_monitor_csv(cjid):
    try:
        data = M.overview(_client(), cjid)
    except StudioError as e:
        return Response(str(e), 400)
    rows = ["rank,username,%s,total,pending_essay" % ",".join(data["aliases"])]
    for r in data["scoreboard"]:
        rows.append("%s,%s,%s,%s,%s" % (r["rank"], r["username"], ",".join(str(r["scores"].get(a, "")) for a in data["aliases"]), r["total"], r["pending"]))
    return Response("\n".join(rows) + "\n", mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="scoreboard.csv"'})


# ---- data contoh (terpisah dari data produksi) ---------------------------------------
@app.route("/api/examples/create", methods=["POST"])
def api_examples_create():
    try:
        cid = X.create_example_course()
    except StudioError as e:
        return jerr(str(e))
    return jsonify({"ok": True, "url": url_for("course_editor", did=cid)})


@app.route("/api/examples/delete", methods=["POST"])
def api_examples_delete():
    return jsonify({"ok": True, "deleted": X.delete_examples()})


# ---- kode awal ("lengkapi kode") -----------------------------------------------------------
@app.route("/p/<pid>/skeleton")
def skeleton_page(pid):
    p = load_project(pid)
    sol = ""
    if p.get("solution"):
        f = PROJECTS_DIR / pid / "solution" / p["solution"]["filename"]
        sol = f.read_text("utf-8", "replace") if f.exists() else ""
    return render_template("skeleton.html", p=p, st=project_status(p), SK=SK_LANGS,
                           data={"pid": pid, "skeletons": p.get("skeletons") or {}, "solution": sol,
                                 "solution_lang": (p.get("solution") or {}).get("lang")})


@app.route("/api/p/<pid>/skeleton", methods=["POST"])
def api_skeleton(pid):
    p = load_project(pid)
    d = request.get_json(force=True, silent=True) or {}
    p["skeletons"] = {k: str(v) for k, v in (d.get("skeletons") or {}).items() if k in SK_LANGS and str(v).strip()}
    save_project(p)
    return jsonify({"ok": True})


@app.route("/api/p/<pid>/skeleton/make", methods=["POST"])
def api_skeleton_make(pid):
    p = load_project(pid)
    d = request.get_json(force=True, silent=True) or {}
    lang, src = d.get("lang"), d.get("source")
    if lang not in SK_LANGS:
        return jerr("Bahasa tidak dikenal.")
    fmt, errs = normalize_format(p["format"])
    try:
        if src == "format":
            if errs:
                return jerr("Format input belum valid: " + errs[0])
            return jsonify({"ok": True, "code": reading_boilerplate(fmt, lang)})
        if src == "solution":
            sol = p.get("solution")
            if not sol or sol["lang"] != lang:
                return jerr("Solusi acuanmu tidak berbahasa %s. Unggah solusi dengan bahasa yang sama di tab Solusi." % SK_LANGS[lang][0])
            text = (PROJECTS_DIR / pid / "solution" / sol["filename"]).read_text("utf-8", "replace")
            if "JPS:BEGIN" not in text:
                return jerr("Tidak ada penanda JPS:BEGIN / JPS:END di solusi. Beri penanda pada bagian yang ingin dikosongkan peserta.")
            return jsonify({"ok": True, "code": skeleton_from_solution(text, lang)})
    except StudioError as e:
        return jerr(str(e))
    return jerr("Sumber tidak dikenal.")


# ---- tarik dari Judgels (sinkron) ------------------------------------------------------------
@app.route("/sync")
def sync_page():
    return render_template("sync.html")


@app.route("/api/sync/list")
def api_sync_list():
    kind = request.args.get("kind", "problem")
    if kind not in ("problem", "lesson", "course"):
        abort(404)

    def fn(c):
        rows, total = PL.list_remote(c, kind, request.args.get("term", ""), int(request.args.get("page", 1) or 1))
        for r in rows:
            loc = PL.find_local("quiz" if r.get("type") == "BUNDLE" else kind, r["jid"], c.base)
            r["local"] = loc["id"] if loc else None
        return {"rows": rows, "total": total}
    return _monitor_call(fn)


@app.route("/api/sync/pull", methods=["POST"])
def api_sync_pull():
    sel = [s for s in (request.get_json(force=True, silent=True) or {}).get("selection", [])
           if s.get("kind") in ("problem", "lesson", "course") and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(s.get("slug", "")))]
    if not sel:
        return jerr("Pilih minimal satu item.")
    if not P.SESSION["password"]:
        return jerr("Belum terhubung ke Judgels. Buka Pengaturan dulu.")
    return jsonify({"ok": True, "job": start_job("pull", "sync", lambda job: PL.pull_many(job, P.connect(), sel)).id})


# ---- ekspor / impor ------------------------------------------------------------------------------
@app.route("/transfer")
def transfer_page():
    items = [{"kind": "course", "id": d["id"], "title": d["title"]} for d in list_docs("course")]
    items += [{"kind": "lesson", "id": d["id"], "title": d["title"]} for d in list_docs("lesson")]
    items += [{"kind": "quiz", "id": d["id"], "title": d["title"]} for d in list_docs("quiz")]
    items += [{"kind": "problem", "id": p["id"], "title": p["title"]} for p in list_projects()]
    return render_template("transfer.html", items=items)


def _download(items):
    try:
        blob, n = T.export_package(items)
    except StudioError as e:
        return Response(str(e), 400)
    name = "jps-%s-%s.jps" % ("export", time.strftime("%Y%m%d-%H%M%S"))
    return Response(blob, mimetype="application/zip", headers={"Content-Disposition": 'attachment; filename="%s"' % name,
                                                              "X-JPS-Items": str(n)})


@app.route("/export/all")
def export_all():
    kinds = request.args.get("kind")
    return _download(T.everything([kinds] if kinds in ("course", "lesson", "quiz", "problem") else None))


@app.route("/export/<kind>/<did>")
def export_one(kind, did):
    if kind not in ("course", "lesson", "quiz", "problem"):
        abort(404)
    (load_project(did) if kind == "problem" else load_doc(did, kind))
    return _download([(kind, did)])


@app.route("/export/selected", methods=["POST"])
def export_selected():
    raw = request.form.getlist("item")
    items = [tuple(x.split(":", 1)) for x in raw if ":" in x]
    items = [(k, i) for k, i in items if k in ("course", "lesson", "quiz", "problem") and (C.PID_RE.match(i) or C.DOC_ID_RE.match(i))]
    return _download(items)


@app.route("/api/import", methods=["POST"])
def api_import_packages():
    files = request.files.getlist("files")
    if not files:
        return jerr("Pilih satu atau lebih berkas .jps.")
    try:
        res = T.import_packages([f.read() for f in files], request.form.get("mode", "copy"), request.form.get("keep_links") == "1")
    except StudioError as e:
        return jerr(str(e))
    return jsonify({"ok": not (res["errors"] and not res["imported"]), **res})


# ---- PURGE (kosongkan database Judgels) ---------------------------------------------------------
@app.route("/purge")
def purge_page():
    return render_template("purge.html", scopes=PG.SCOPES)


@app.route("/api/purge/preview", methods=["POST"])
def api_purge_preview():
    d = request.get_json(force=True, silent=True) or {}
    try:
        return jsonify({"ok": True, **PG.preview(d, d.get("scopes") or [])})
    except StudioError as e:
        return jerr(str(e))


@app.route("/api/purge/run", methods=["POST"])
def api_purge_run():
    d = request.get_json(force=True, silent=True) or {}
    token, code, words = d.get("token", ""), d.get("code", ""), d.get("words", "")
    return jsonify({"ok": True, "job": start_job("purge", "purge", lambda job: PG.execute(job, token, code, words)).id})


def main():
    ap = argparse.ArgumentParser(description="Judgels Problem Studio")
    ap.add_argument("--host", default="127.0.0.1", help="default 127.0.0.1 (hanya laptop ini)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 5050)))
    a = ap.parse_args()
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    print("\n  Judgels Problem Studio  ->  http://%s:%d\n  Workspace: %s\n" % (
        "localhost" if a.host == "127.0.0.1" else a.host, a.port, WORKSPACE))
    app.run(host=a.host, port=a.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
