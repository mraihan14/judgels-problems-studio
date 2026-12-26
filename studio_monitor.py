# -*- coding: utf-8 -*-
"""Monitor kontes: statistik, scoreboard programming & bundle, penilaian esai manual.

Kenapa dihitung di JPS (dari judgels-master):
 - Judgels TIDAK punya fitur menilai esai: EssayItemEngine.calculateScore selalu 0 ("graded manually"), tanpa endpoint nilai.
 - Scoreboard bundle bawaan membulatkan skor ke integer dan menghitung esai = 0 (BundleScoreboardProcessor).
 - Endpoint daftar /v2/contests/submissions/bundle memuat butir dari SEMUA soal kontes; satu soal yang butirnya belum
   ter-commit membuat seluruh endpoint HTTP 500. Karena itu JPS memakai /summary per peserta (hanya soal BUNDLE)."""
import json
import re
from concurrent.futures import ThreadPoolExecutor

import studio_core as C
from studio_core import StudioError

GRADES_FILE = C.WORKSPACE / "essay_grades.json"


def _as_list(d):
    data = d.get("data", d) if isinstance(d, dict) else d
    if isinstance(data, dict):
        return data.get("page", [])
    return data if isinstance(data, list) else []


def load_grades():
    try:
        return json.loads(GRADES_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def set_grade(contest, user_jid, item_jid, score):
    g = load_grades()
    key = "%s|%s" % (user_jid, item_jid)
    if score in (None, ""):
        g.get(contest, {}).pop(key, None)
    else:
        g.setdefault(contest, {})[key] = float(score)
    C.WORKSPACE.mkdir(parents=True, exist_ok=True)
    GRADES_FILE.write_text(json.dumps(g, indent=1), "utf-8")


def list_contests(c, active=True):
    d = c.get("/v2/contests/active") if active else c.get("/v2/contests")
    out = []
    for x in _as_list(d):
        ct = x.get("contest", x)
        out.append({"jid": ct.get("jid"), "slug": ct.get("slug"), "name": ct.get("name"), "style": ct.get("style"),
                    "beginTime": ct.get("beginTime"), "duration": ct.get("duration")})
    return out


def _rank(rows):
    rows.sort(key=lambda r: (-r["total"], r["last"]))
    for i, r in enumerate(rows):
        r["rank"] = i + 1 if i == 0 or r["total"] != rows[i - 1]["total"] else rows[i - 1]["rank"]
    return rows


def _log_id(text):
    m = re.search(r"\bID ([0-9a-f]{8,})", text or "")
    return m.group(1) if m else None


def diagnose(c, contest_jid, problems, bundle):
    """Cari soal kontes yang membuat server error (umumnya butir/versi belum ter-commit)."""
    bad = []
    for p in problems:
        try:
            if bundle:
                c.get("/v2/contests/%s/problems/%s/bundle/worksheet" % (contest_jid, p["alias"]))
            else:
                c.get("/v2/contests/%s/problems/%s/programming/worksheet" % (contest_jid, p["alias"]))
        except C.StudioError as e:
            if "HTTP 500" in str(e) or "HTTP 404" in str(e):
                bad.append(p["alias"])
    return bad


def explain_500(c, contest_jid, problems, bundle, err):
    bad = diagnose(c, contest_jid, problems, bundle)
    lid = _log_id(str(err))
    msg = "Server Judgels error 500 saat memuat data kontes ini."
    if bad:
        msg += " Soal yang tidak bisa dimuat server: %s. " % ", ".join(bad)
        msg += ("Biasanya soal itu belum ter-commit atau butirnya hilang. Perbaikan: buka soal/kuis tersebut di JPS "
                "lalu klik Terbitkan lagi (commit dilakukan otomatis), atau commit manual di Admin Judgels.")
    else:
        msg += " Tidak ada soal tunggal yang terdeteksi bermasalah."
    if lid:
        msg += " Detail teknis: cari Log ID %s di log server (docker compose logs judgels-server | grep %s)." % (lid, lid)
    return StudioError(msg)


def _all_pages(c, path, **params):
    items, profiles, page = [], {}, 1
    while page <= 100:
        d = c.get(path, page=page, **params)
        data = d.get("data", {})
        rows = data.get("page", []) if isinstance(data, dict) else data
        items += rows
        profiles.update(d.get("profilesMap", {}))
        total = data.get("totalCount", len(items)) if isinstance(data, dict) else len(items)
        if not rows or len(items) >= total:
            break
        page += 1
    return items, profiles


def _essay_info(c, problems):
    """itemJid -> {max, question} untuk butir esai (opsional; gagal = tanpa info)."""
    info = {}
    for p in problems:
        try:
            d = c.get("/v4/problems/%s/items" % p["problemJid"])
        except C.StudioError:
            continue
        for it in d.get("data", []):
            if it.get("type") == "ESSAY":
                cfg = it.get("config") or {}
                info[it["jid"]] = {"max": cfg.get("score"), "question": C.strip_html(cfg.get("statement", ""))[:300]}
    return info


def overview(c, contest_jid):
    prob_resp = c.get("/v2/contests/%s/problems" % contest_jid)
    problems = prob_resp.get("data", [])
    contest = None
    for active in (True, False):
        try:
            contest = next((x for x in list_contests(c, active) if x["jid"] == contest_jid), None)
        except C.StudioError:
            contest = None
        if contest:
            break
    bundle = ((contest or {}).get("style") or "") == "BUNDLE"
    try:
        cont = c.get("/v2/contests/%s/contestants/approved" % contest_jid)
        users = {j: (cont.get("profilesMap", {}).get(j) or {}).get("username", j) for j in cont.get("data", [])}
    except C.StudioError:
        users = {}
    alias_of = {p["problemJid"]: p["alias"] for p in problems}
    result = {"contest": contest or {"jid": contest_jid}, "bundle": bundle, "contestants": len(users) if users else None,
              "problems": [], "scoreboard": [], "essays": [], "submissions": 0, "aliases": [p["alias"] for p in problems]}
    try:
        (_bundle if bundle else _programming)(c, contest_jid, problems, alias_of, users, result)
    except C.StudioError as e:
        if "HTTP 500" in str(e):
            raise explain_500(c, contest_jid, problems, bundle, e)
        raise
    return result


def _bundle(c, cid, problems, alias_of, users, result):
    grades = load_grades().get(cid, {})
    einfo = _essay_info(c, problems)

    def fetch(item):
        uj, un = item
        return uj, un, c.get("/v2/contests/submissions/bundle/summary", contestJid=cid, username=un)

    rows, essays = [], []
    pstat = {p["alias"]: {"users": set(), "total": 0.0, "n": 0} for p in problems}
    nsubs = 0
    with ThreadPoolExecutor(6) as ex:
        for uj, un, s in ex.map(fetch, list(users.items())):
            scores, pending, last, answered = {}, 0, "", 0
            subs = s.get("submissionsByItemJid", {})
            for pj, itemjids in (s.get("itemJidsByProblemJid") or {}).items():
                alias = (s.get("problemAliasesMap") or {}).get(pj) or alias_of.get(pj, "?")
                total = 0.0
                for no, ij in enumerate(itemjids, 1):
                    sub = subs.get(ij)
                    if not sub:
                        continue
                    nsubs += 1
                    answered += 1
                    last = max(last, sub.get("time") or "")
                    pstat.setdefault(alias, {"users": set(), "total": 0.0, "n": 0})["users"].add(uj)
                    if (s.get("itemTypesMap") or {}).get(ij) == "ESSAY":
                        manual = grades.get("%s|%s" % (uj, ij))
                        if manual is None:
                            pending += 1
                        total += manual or 0.0
                        essays.append({"user": un, "userJid": uj, "itemJid": ij, "problem": alias, "item": no,
                                       "answer": sub.get("answer", ""), "score": manual, "time": sub.get("time"),
                                       "max": (einfo.get(ij) or {}).get("max"), "question": (einfo.get(ij) or {}).get("question", "")})
                    else:
                        total += float(((sub.get("grading") or {}).get("score")) or 0.0)
                scores[alias] = round(total, 4)
            for a, v in scores.items():
                pstat[a]["total"] += v
                pstat[a]["n"] += 1
            if answered:
                rows.append({"username": un, "scores": scores, "total": round(sum(scores.values()), 4), "last": last, "pending": pending})
    for p in problems:
        st = pstat[p["alias"]]
        result["problems"].append({"alias": p["alias"], "submissions": None, "users": len(st["users"]),
                                   "correct": None, "points": p.get("points"),
                                   "avg": round(st["total"] / st["n"], 2) if st["n"] else None})
    result["scoreboard"], result["submissions"] = _rank(rows), nsubs
    result["essays"] = sorted(essays, key=lambda e: (e["problem"], e["item"], e["user"]))


def _programming(c, cid, problems, alias_of, users, result):
    subs, profiles = _all_pages(c, "/v2/contests/submissions/programming", contestJid=cid)
    best, stats = {}, {p["problemJid"]: {"subs": 0, "users": set(), "ac": set()} for p in problems}
    for s in subs:
        g = s.get("latestGrading") or {}
        score = g.get("score", 0) or 0
        uj, pj = s["userJid"], s["problemJid"]
        if pj in stats:
            stats[pj]["subs"] += 1
            stats[pj]["users"].add(uj)
            if (g.get("verdict") or {}).get("code") == "AC":
                stats[pj]["ac"].add(uj)
        cur = best.get((uj, pj))
        if cur is None or score > cur["score"]:
            best[(uj, pj)] = {"score": score, "time": s["time"]}
    agg = {}
    for (uj, pj), b in best.items():
        u = agg.setdefault(uj, {"scores": {}, "last": ""})
        u["scores"][alias_of.get(pj, "?")] = b["score"]
        u["last"] = max(u["last"], b["time"])
    rows = [{"username": profiles.get(uj, {}).get("username", users.get(uj, uj)), "scores": u["scores"],
             "total": sum(u["scores"].values()), "last": u["last"], "pending": 0} for uj, u in agg.items()]
    for p in problems:
        st = stats[p["problemJid"]]
        result["problems"].append({"alias": p["alias"], "submissions": st["subs"], "users": len(st["users"]),
                                   "correct": len(st["ac"]), "points": p.get("points"), "avg": None})
    result["scoreboard"], result["submissions"] = _rank(rows), len(subs)
