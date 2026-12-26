"""Perluasan mock: endpoint BACA (tarik dari Judgels), media, summary bundle, worksheet."""
from flask import request, jsonify, Response
from mock_v2 import make_mock_v2

def make_mock_v3(opts=None):
    app = make_mock_v2(opts or {})
    S = app.S
    def ok(): return request.headers.get("Authorization") == "Bearer " + S["token"]
    def kind(p): return "BUNDLE" if p["engine"] == "Bundle" else "PROGRAMMING"
    @app.before_request
    def auth3():
        if request.path.startswith("/api/v4/") and request.method == "GET" and not ok():
            return jsonify({"errorName": "Unauthorized"}), 401
    # --- soal
    @app.route("/api/v4/problems", methods=["GET"])
    def plist():
        rows = [{"jid": j, "slug": p["slug"], "type": kind(p), "additionalNote": p.get("note", "")} for j, p in S["problems"].items()
                if request.args.get("term", "") in p["slug"]]
        return jsonify({"data": {"page": rows, "totalCount": len(rows)}})
    @app.route("/api/v4/problems/slug/<slug>", methods=["GET"])
    def pslug(slug):
        for j, p in S["problems"].items():
            if p["slug"] == slug: return jsonify({"jid": j, "slug": slug, "type": kind(p)})
        return jsonify({"errorName": "ProblemNotFound"}), 404
    @app.route("/api/v4/problems/<jid>", methods=["GET"])
    def pget(jid):
        p = S["problems"].get(jid)
        return jsonify({"jid": jid, "slug": p["slug"], "type": kind(p)}) if p else (jsonify({}), 404)
    @app.route("/api/v4/problems/<jid>/statement", methods=["GET"])
    def pst(jid): return jsonify(S["problems"][jid]["statement"])
    @app.route("/api/v4/problems/<jid>/statement/media", methods=["GET"])
    def pml(jid): return jsonify({"data": [{"name": n, "size": len(b)} for n, b in S["problems"][jid]["media"].items()]})
    @app.route("/api/v4/problems/<jid>/statement/media/<name>", methods=["GET", "DELETE"])
    def pmd(jid, name):
        m = S["problems"][jid]["media"]
        if request.method == "DELETE": m.pop(name, None); S.setdefault("deleted_media", []).append(name); return "", 204
        return Response(m[name], mimetype="application/octet-stream")
    @app.route("/api/v4/problems/<jid>/grading/test-data/<name>", methods=["GET"])
    def ptd(jid, name): return Response(S["problems"][jid]["files"][name])
    @app.route("/api/v4/problems/<jid>/editorial", methods=["GET"])
    def edget(jid): return jsonify({"text": S["editorials"][jid]["text"]})
    @app.route("/api/v4/problems/<jid>/editorial/media", methods=["GET"])
    def edml(jid): return jsonify({"data": []})
    # --- materi
    @app.route("/api/v4/lessons", methods=["GET"])
    def llist():
        rows = [{"jid": j, "slug": l["slug"], "additionalNote": ""} for j, l in S["lessons"].items()]
        return jsonify({"data": {"page": rows, "totalCount": len(rows)}})
    @app.route("/api/v4/lessons/slug/<slug>", methods=["GET"])
    def lslug(slug):
        for j, l in S["lessons"].items():
            if l["slug"] == slug: return jsonify({"jid": j, "slug": slug})
        return jsonify({}), 404
    @app.route("/api/v4/lessons/<jid>/statement", methods=["GET"])
    def lst(jid): return jsonify(S["lessons"][jid]["statement"])
    @app.route("/api/v4/lessons/<jid>/statement/media", methods=["GET"])
    def lml(jid): return jsonify({"data": [{"name": n} for n in S["lessons"][jid]["media"]]})
    @app.route("/api/v4/lessons/<jid>/statement/media/<name>", methods=["GET"])
    def lmd(jid, name): return Response(S["lessons"][jid]["media"][name])
    # --- course & chapter
    @app.route("/api/v2/courses", methods=["GET"])
    def clist(): return jsonify({"data": [{"jid": j, **{k: c[k] for k in ("slug", "name", "description")}} for j, c in S["courses"].items()]})
    @app.route("/api/v2/courses/slug/<slug>", methods=["GET"])
    def cslug(slug):
        for j, c in S["courses"].items():
            if c["slug"] == slug: return jsonify({"jid": j, **{k: c[k] for k in ("slug", "name", "description")}})
        return jsonify({}), 404
    @app.route("/api/v2/courses/<jid>/chapters", methods=["GET"])
    def cch2(jid):
        ch = S["courses"][jid]["chapters"]
        return jsonify({"data": ch, "chaptersMap": {x["chapterJid"]: {"name": S["chapters"][x["chapterJid"]]["name"]} for x in ch}})
    @app.route("/api/v2/chapters/<jid>/lessons", methods=["GET"])
    def chl2(jid):
        by = {l["slug"]: j for j, l in S["lessons"].items()}
        ls = S["chapters"][jid]["lessons"]
        return jsonify({"data": [{"alias": x["alias"], "lessonJid": by[x["slug"]]} for x in ls], "lessonsMap": {by[x["slug"]]: {"slug": x["slug"]} for x in ls}})
    @app.route("/api/v2/chapters/<jid>/problems", methods=["GET"])
    def chp2(jid):
        by = {p["slug"]: j for j, p in S["problems"].items()}
        ps = S["chapters"][jid]["problems"]
        return jsonify({"data": [{"alias": x["alias"], "problemJid": by[x["slug"]], "type": x["type"]} for x in ps],
                        "problemsMap": {by[x["slug"]]: {"slug": x["slug"], "type": x["type"]} for x in ps}})
    # --- monitor bundle
    @app.route("/api/v2/contests/submissions/bundle/summary")
    def summ():
        c = next(x for x in S["contests"] if x["contest"]["jid"] == request.args["contestJid"])
        if c.get("summary_500"): return jsonify({"code": 500, "message": "There was an error processing your request. It has been logged (ID a2203b31ffba3021)."}), 500
        return jsonify(c["summaries"][request.args["username"]])
    @app.route("/api/v2/contests/<jid>/problems/<alias>/bundle/worksheet")
    def ws(jid, alias):
        c = next(x for x in S["contests"] if x["contest"]["jid"] == jid)
        if alias in c.get("broken", []): return jsonify({"code": 500}), 500
        return jsonify({})
    return app
