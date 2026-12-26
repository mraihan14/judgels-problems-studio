"""Mock server Judgels. Bentuk request/response dimodelkan dari kode judgels-master:
ProblemResource, ProblemStatementResource, ProblemGradingResource, ProblemVersionResource, SessionResource."""
import io, json, re, secrets, zipfile, threading
from flask import Flask, request, jsonify

def make_mock(opts=None):
    opts = opts or {}
    app = Flask("mock")
    S = {"problems": {}, "calls": [], "token": "tok-" + secrets.token_hex(4), "taken_slugs": set(opts.get("taken", []))}
    ENG = {"Batch", "BatchWithSubtasks", "Bundle"}

    def err(code, name, status=400):
        return jsonify({"errorName": name, "message": name}), status

    @app.before_request
    def log():
        S["calls"].append((request.method, request.path))
        if request.path.startswith("/api/v4/") and request.headers.get("Authorization") != "Bearer " + S["token"]:
            return err(401, "Unauthorized", 401)

    @app.route("/api/v2/session/login", methods=["POST"])
    def login():
        d = request.get_json()
        if set(d) != {"usernameOrEmail", "password"}: return err(0, "BadRequest")
        if d["usernameOrEmail"] == "superadmin" and d["password"] == "superadmin123":
            return jsonify({"token": S["token"]})
        return err(0, "Forbidden", 403)

    @app.route("/api/v4/problems", methods=["POST"])
    def create():
        d = request.get_json()
        if set(d) != {"slug", "gradingEngine", "additionalNote", "initialLanguage"}: return err(0, "BadRequest")
        if d["gradingEngine"] not in ENG or d["initialLanguage"] not in ("id-ID", "en-US"): return err(0, "BadRequest")
        if not re.fullmatch(r"[a-zA-Z0-9-]{3,75}", d["slug"]): return err(0, "BadRequest")
        if d["slug"] in S["taken_slugs"] or any(p["slug"] == d["slug"] for p in S["problems"].values()):
            return err(0, "ProblemSlugAlreadyExists")
        jid = "JIDPROG" + secrets.token_urlsafe(17)[:23].replace("_", "x").replace("-", "y")
        S["problems"][jid] = {"jid": jid, "slug": d["slug"], "engine": d["gradingEngine"], "lang": d["initialLanguage"],
                              "files": {}, "media": {}, "statement": None, "config": None, "commits": [], "note": d["additionalNote"]}
        return jsonify({"id": len(S["problems"]), "jid": jid, "slug": d["slug"], "authorJid": "JIDUSERx", "additionalNote": d["additionalNote"],
                        "lastUpdateTime": 0, "type": "PROGRAMMING"})

    def P(jid):
        return S["problems"].get(jid)

    @app.route("/api/v4/problems/slug/<slug>")
    def by_slug(slug):
        for p in S["problems"].values():
            if p["slug"] == slug: return jsonify({"jid": p["jid"], "slug": slug})  # sengaja tanpa "type": menguji deteksi jenis soal
        return err(0, "NotFound", 404)

    @app.route("/api/v4/problems/<jid>/statement", methods=["POST"])
    def stmt(jid):
        p = P(jid)
        if not p or request.args.get("language") != p["lang"]: return err(0, "BadRequest")
        d = request.get_json()
        if set(d) != {"title", "text"}: return err(0, "BadRequest")
        p["statement"] = d
        return "", 204

    @app.route("/api/v4/problems/<jid>/statement/media", methods=["POST"])
    def media(jid):
        f = request.files.get("file")
        if not f or not f.filename or f.filename.startswith(".") or "/" in f.filename: return err(0, "BadRequest")
        P(jid)["media"][f.filename] = f.read()
        return "", 204

    @app.route("/api/v4/problems/<jid>/grading/test-data/zip", methods=["POST"])
    def td_zip(jid):
        if opts.get("fail_zip"): return err(0, "Boom", 500)
        f = request.files.get("file")
        with zipfile.ZipFile(io.BytesIO(f.read())) as z:
            for n in z.namelist():
                P(jid)["files"][n] = z.read(n)
        return "", 204

    @app.route("/api/v4/problems/<jid>/grading/test-data", methods=["POST", "GET"])
    def td(jid):
        p = P(jid)
        if request.method == "GET":
            return jsonify({"data": [{"name": n, "size": len(b), "lastModifiedTime": 0} for n, b in p["files"].items()]})
        f = request.files.get("file")
        if not f or f.filename.startswith(".") or "/" in f.filename: return err(0, "BadRequest")
        p["files"][f.filename] = f.read()
        return "", 204

    @app.route("/api/v4/problems/<jid>/grading/config", methods=["GET", "PUT"])
    def cfg(jid):
        p = P(jid)
        if request.method == "GET": return jsonify({"engine": p["engine"], "config": p["config"]})
        d = request.get_json()
        if d.get("engine") != p["engine"]: return err(0, "BadRequest")
        c = d["config"]
        allowed = {"timeLimit", "memoryLimit", "testData", "subtaskPoints", "customScorer"}
        if set(c) - allowed or not {"timeLimit", "memoryLimit", "testData"} <= set(c): return err(0, "BadRequest")
        if p["engine"] == "BatchWithSubtasks" and "subtaskPoints" not in c: return err(0, "BadRequest")
        if p["engine"] == "Batch" and "subtaskPoints" in c: return err(0, "BadRequest")
        for g in c["testData"]:
            if set(g) != {"id", "testCases"}: return err(0, "BadRequest")
            for t in g["testCases"]:
                if set(t) != {"input", "output", "subtaskIds"}: return err(0, "BadRequest")
                if t["input"] not in p["files"] or t["output"] not in p["files"]: return err(0, "MissingFile")
        p["config"] = c
        return "", 204

    @app.route("/api/v4/problems/<jid>/versions/local/commit", methods=["POST"])
    def commit(jid):
        d = request.get_json()
        if set(d) != {"title", "description"}: return err(0, "BadRequest")
        P(jid)["commits"].append(d)
        return "", 204

    @app.route("/_state")
    def state():
        return jsonify({"calls": S["calls"], "problems": {k: {**v, "files": sorted(v["files"]), "media": sorted(v["media"])} for k, v in S["problems"].items()}})

    app.S = S
    return app

def serve(app, port=0):
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", port, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_port
