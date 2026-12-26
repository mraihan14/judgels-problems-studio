"""Perluasan mock Judgels: lesson, item bundle, editorial, chapter, course, kontes."""
import secrets
from flask import request, jsonify
from mock_judgels import make_mock

def make_mock_v2(opts=None):
    app = make_mock(opts)
    S = app.S
    S.update(lessons={}, chapters={}, courses={}, editorials={}, items={}, contests=opts.get("contests", []) if opts else [], calls2=[])
    def need_auth():
        return request.headers.get("Authorization") == "Bearer " + S["token"]
    def err(name, code=400):
        return jsonify({"errorName": name}), code
    @app.before_request
    def auth2():
        if request.path.startswith("/api/v2/") and not request.path.endswith("/session/login") and not need_auth():
            return err("Unauthorized", 401)
    # lessons
    @app.route("/api/v4/lessons", methods=["POST"])
    def lc():
        d = request.get_json()
        if set(d) != {"slug", "additionalNote", "initialLanguage"}: return err("BadRequest")
        if any(l["slug"] == d["slug"] for l in S["lessons"].values()): return err("LessonSlugAlreadyExists")
        jid = "JIDLESS" + secrets.token_hex(8)
        S["lessons"][jid] = {"jid": jid, "slug": d["slug"], "statement": None, "media": {}, "commits": []}
        return jsonify({"jid": jid, "slug": d["slug"]})
    @app.route("/api/v4/lessons/<jid>/statement", methods=["POST"])
    def ls(jid):
        d = request.get_json()
        if set(d) != {"title", "text"} or not request.args.get("language"): return err("BadRequest")
        S["lessons"][jid]["statement"] = d; return "", 204
    @app.route("/api/v4/lessons/<jid>/statement/media", methods=["POST"])
    def lm(jid):
        f = request.files["file"]; S["lessons"][jid]["media"][f.filename] = f.read(); return "", 204
    @app.route("/api/v4/lessons/<jid>/versions/local/commit", methods=["POST"])
    def lcm(jid):
        S["lessons"][jid]["commits"].append(request.get_json()); return "", 204
    # items & editorial
    @app.route("/api/v4/problems/<jid>/items", methods=["GET", "POST"])
    def items(jid):
        it = S["items"].setdefault(jid, {})
        if request.method == "GET": return jsonify({"data": [{"jid": k, "type": v["type"], "meta": "", "config": v["config"]} for k, v in it.items()]})
        t = request.get_json()["type"]; ij = "JIDITEM" + secrets.token_hex(6); it[ij] = {"type": t, "config": None}; return jsonify({"jid": ij, "type": t})
    @app.route("/api/v4/problems/<jid>/items/<ij>", methods=["PUT", "DELETE"])
    def item(jid, ij):
        if request.method == "DELETE": S["items"][jid].pop(ij); return "", 204
        d = request.get_json()
        if set(d) != {"type", "meta", "config"} or d["type"] != S["items"][jid][ij]["type"]: return err("BadRequest")
        c = d["config"]; need = {"MULTIPLE_CHOICE": {"statement", "score", "penalty", "choices"}, "SHORT_ANSWER": {"statement", "score", "penalty", "inputValidationRegex", "gradingRegex"},
                                 "ESSAY": {"statement", "score"}, "STATEMENT": {"statement"}}[d["type"]]
        if set(c) != need: return err("BadRequest")
        S["items"][jid][ij]["config"] = c; return "", 204
    @app.route("/api/v4/problems/<jid>/editorial/exists")
    def ed_exists(jid): return jsonify(jid in S["editorials"])
    @app.route("/api/v4/problems/<jid>/editorial", methods=["POST", "PUT"])
    def ed(jid):
        if request.method == "POST": S["editorials"][jid] = {"text": None}
        else:
            if jid not in S["editorials"] or "text" not in request.get_json(): return err("BadRequest")
            S["editorials"][jid]["text"] = request.get_json()["text"]
        return "", 204
    @app.route("/api/v4/problems/<jid>/editorial/media", methods=["POST"])
    def edm(jid): return "", 204
    # chapters & courses
    @app.route("/api/v2/chapters", methods=["POST"])
    def chc():
        jid = "JIDCHAP" + secrets.token_hex(6); S["chapters"][jid] = {"name": request.get_json()["name"], "lessons": [], "problems": []}; return jsonify({"jid": jid})
    @app.route("/api/v2/chapters/<jid>", methods=["POST"])
    def chu(jid): S["chapters"][jid]["name"] = request.get_json()["name"]; return "", 204
    @app.route("/api/v2/chapters/<jid>/lessons", methods=["PUT"])
    def chl(jid):
        d = request.get_json(); slugs = {l["slug"] for l in S["lessons"].values()}
        for x in d:
            if set(x) != {"alias", "slug"} or x["slug"] not in slugs: return err("BadRequest")
        S["chapters"][jid]["lessons"] = d; return "", 204
    @app.route("/api/v2/chapters/<jid>/problems", methods=["PUT"])
    def chp(jid):
        d = request.get_json(); slugs = {p["slug"] for p in S["problems"].values()}
        for x in d:
            if set(x) != {"alias", "slug", "type"} or x["slug"] not in slugs or x["type"] not in ("PROGRAMMING", "BUNDLE"): return err("BadRequest")
        S["chapters"][jid]["problems"] = d; return "", 204
    @app.route("/api/v2/courses", methods=["POST"])
    def cc():
        d = request.get_json()
        if set(d) != {"slug", "name", "description"}: return err("BadRequest")
        if any(c["slug"] == d["slug"] for c in S["courses"].values()): return err("CourseSlugAlreadyExists")
        jid = "JIDCOUR" + secrets.token_hex(6); S["courses"][jid] = dict(d, chapters=[]); return jsonify({"jid": jid})
    @app.route("/api/v2/courses/<jid>", methods=["POST"])
    def cu(jid): S["courses"][jid].update(request.get_json()); return "", 204
    @app.route("/api/v2/courses/<jid>/chapters", methods=["PUT"])
    def cch(jid):
        d = request.get_json()
        for x in d:
            if set(x) != {"alias", "chapterJid"} or x["chapterJid"] not in S["chapters"]: return err("BadRequest")
        S["courses"][jid]["chapters"] = d; return "", 204
    # kontes
    @app.route("/api/v2/contests/active")
    def active(): return jsonify({"data": [c["contest"] for c in S["contests"]]})
    @app.route("/api/v2/contests")
    def allc(): return jsonify({"data": {"page": [c["contest"] for c in S["contests"]], "totalCount": len(S["contests"])}})
    def C_(jid): return next(c for c in S["contests"] if c["contest"]["jid"] == jid)
    @app.route("/api/v2/contests/<jid>/problems")
    def cprobs(jid): return jsonify({"data": C_(jid)["problems"], "totalSubmissionsMap": {}})
    @app.route("/api/v2/contests/<jid>/contestants/approved")
    def ccont(jid):
        c = C_(jid); return jsonify({"data": list(c["profiles"]), "profilesMap": c["profiles"]})
    def subs(kind):
        c = C_(request.args["contestJid"]); rows = c[kind] if int(request.args.get("page", 1)) == 1 else []
        return jsonify({"data": {"page": rows, "totalCount": len(c[kind])}, "profilesMap": c["profiles"],
                        "problemAliasesMap": {}, "itemNumbersMap": c.get("itemNumbers", {}), "itemTypesMap": c.get("itemTypes", {})})
    @app.route("/api/v2/contests/submissions/programming")
    def sp(): return subs("programming")
    @app.route("/api/v2/contests/submissions/bundle")
    def sb(): return subs("bundle")
    return app
