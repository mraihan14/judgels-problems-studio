# -*- coding: utf-8 -*-
"""Ekspor / impor paket JPS (.jps = zip). Satu paket boleh berisi banyak item.

Isi paket:
  jps-manifest.json                      {"format": "jps-package", "version": 1, "items": [{kind, id, title}]}
  docs/<id>.json                         materi / kuis / course
  projects/<id>/project.json             soal programming (+ statement.pdf, solution/, tc/)
  media/<id>/<file>                      gambar, audio, video, PDF yang dipakai teks
Course otomatis membawa semua materi/kuis/soal di dalamnya."""
import io
import json
import re
import shutil
import zipfile

import studio_core as C
from studio_core import StudioError

FORMAT, VERSION = "jps-package", 1
MAX_PACKAGE = 400 * 1024 * 1024


def _refs_of_course(doc):
    return [(e["kind"], e["ref"]) for ch in doc["data"]["chapters"] for e in ch["entries"]]


def collect(items):
    """items: [(kind, id)] -> daftar unik (kind, id) termasuk dependensi course."""
    out, seen = [], set()

    def add(kind, did):
        if (kind, did) in seen:
            return
        seen.add((kind, did))
        out.append((kind, did))
        if kind == "course":
            try:
                for k, r in _refs_of_course(C.load_doc(did, "course")):
                    add(k, r)
            except Exception:  # noqa: BLE001  (dokumen hilang: dilewati)
                pass

    for k, i in items:
        add(k, i)
    return out


def everything(kinds=None):
    kinds = kinds or ["course", "lesson", "quiz", "problem"]
    out = []
    for k in kinds:
        if k == "problem":
            out += [("problem", p["id"]) for p in C.list_projects()]
        else:
            out += [(k, d["id"]) for d in C.list_docs(k)]
    return out


def export_package(items):
    items = collect(items)
    if not items:
        raise StudioError("Tidak ada item untuk diekspor.")
    buf = io.BytesIO()
    manifest = {"format": FORMAT, "version": VERSION, "exported_at": C.now_iso(), "items": []}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for kind, did in items:
            if kind == "problem":
                d = C.PROJECTS_DIR / did
                if not (d / "project.json").exists():
                    continue
                p = json.loads((d / "project.json").read_text("utf-8"))
                manifest["items"].append({"kind": kind, "id": did, "title": p["title"]})
                for f in d.rglob("*"):
                    rel = f.relative_to(d)
                    if f.is_file() and rel.parts[0] != "build":
                        z.write(f, "projects/%s/%s" % (did, rel.as_posix()))
            else:
                f = C.DOCS_DIR / (did + ".json")
                if not f.exists():
                    continue
                doc = json.loads(f.read_text("utf-8"))
                manifest["items"].append({"kind": kind, "id": did, "title": doc["title"]})
                z.write(f, "docs/%s.json" % did)
            md = C.MEDIA_DIR / did
            if md.exists():
                for m in md.rglob("*"):
                    if m.is_file():
                        z.write(m, "media/%s/%s" % (did, m.relative_to(md).as_posix()))
        z.writestr("jps-manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
    if not manifest["items"]:
        raise StudioError("Tidak ada item yang bisa diekspor.")
    return buf.getvalue(), len(manifest["items"])


# ----------------------------------------------------------------------------- impor
def _safe_member(name):
    return not (name.startswith("/") or ".." in name.split("/") or "\\" in name or ":" in name)


def read_package(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise StudioError("Berkas bukan paket JPS yang valid (bukan zip).")
    if sum(i.file_size for i in z.infolist()) > MAX_PACKAGE:
        raise StudioError("Paket terlalu besar (> 400 MB setelah diekstrak).")
    if "jps-manifest.json" not in z.namelist():
        raise StudioError("Berkas ini bukan paket JPS (jps-manifest.json tidak ada).")
    man = json.loads(z.read("jps-manifest.json"))
    if man.get("format") != FORMAT or int(man.get("version", 0)) > VERSION:
        raise StudioError("Format paket tidak dikenal atau lebih baru dari JPS ini.")
    return z, man


def _swap_media(text, old, new):
    return (text or "").replace("/media/%s/" % old, "/media/%s/" % new)


def _rewrite_doc(doc, old, new):
    d = doc["data"]
    if doc["kind"] == "lesson":
        d["html"] = _swap_media(d.get("html"), old, new)
    elif doc["kind"] == "quiz":
        d["intro"], d["editorial"] = _swap_media(d.get("intro"), old, new), _swap_media(d.get("editorial"), old, new)
        for it in d.get("items", []):
            it["html"] = _swap_media(it.get("html"), old, new)
            for ch in it.get("choices", []):
                ch["html"] = _swap_media(ch.get("html"), old, new)
    else:
        d["description"] = _swap_media(d.get("description"), old, new)


def import_packages(blobs, mode="copy", keep_links=False):
    """blobs: [bytes]. mode: 'copy' (id baru, aman) | 'overwrite' (pakai id yang sama, timpa). Return ringkasan."""
    if mode not in ("copy", "overwrite"):
        raise StudioError("Mode impor tidak valid.")
    idmap, result, errors, pending_courses = {}, [], [], []
    taken_docs = {d.get("slug") for d in C.list_docs()}
    taken_proj = {p["slug"] for p in C.list_projects()}
    C.DOCS_DIR.mkdir(parents=True, exist_ok=True)
    C.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

    packages = []
    for n, blob in enumerate(blobs, 1):
        try:
            packages.append(read_package(blob))
        except StudioError as e:
            errors.append("Berkas %d: %s" % (n, e))

    for z, man in packages:
        names = [m for m in z.namelist() if _safe_member(m)]
        for it in man.get("items", []):
            kind, old = it.get("kind"), it.get("id")
            if (kind, old) in idmap:
                continue  # item yang sama dari paket lain: pakai yang pertama
            try:
                if kind == "problem":
                    if not C.PID_RE.match(old or ""):
                        raise StudioError("ID soal tidak valid.")
                    p = json.loads(z.read("projects/%s/project.json" % old))
                    if mode == "copy":
                        slug, new = C.make_ids(p["title"], taken_slugs=taken_proj)
                        taken_proj.add(slug)
                        p["slug"] = slug
                    else:
                        new = old
                        shutil.rmtree(C.PROJECTS_DIR / new, ignore_errors=True)
                    idmap[(kind, old)] = new
                    d = C.PROJECTS_DIR / new
                    d.mkdir(parents=True, exist_ok=True)
                    prefix = "projects/%s/" % old
                    for m in names:
                        if m.startswith(prefix) and not m.endswith("/") and m != prefix + "project.json":
                            t = d / m[len(prefix):]
                            t.parent.mkdir(parents=True, exist_ok=True)
                            t.write_bytes(z.read(m))
                    p["id"], p["local_jid"] = new, (new if mode == "copy" else p.get("local_jid", new))
                    p["statement_html"] = _swap_media(p.get("statement_html"), old, new)
                    p["editorial_html"] = _swap_media(p.get("editorial_html"), old, new)
                    if not keep_links:
                        p["judgels"] = None
                    C.save_project(p)
                    result.append({"kind": kind, "title": p["title"], "id": new})
                elif kind in ("lesson", "quiz", "course"):
                    if not C.DOC_ID_RE.match(old or ""):
                        raise StudioError("ID dokumen tidak valid.")
                    doc = json.loads(z.read("docs/%s.json" % old))
                    if doc.get("kind") != kind:
                        raise StudioError("Jenis dokumen tidak cocok.")
                    if mode == "copy":
                        new = C.new_id(C.KINDS[kind])
                        if doc["slug"] in taken_docs:
                            doc["slug"], _ = C.make_ids(doc["title"], taken_slugs=taken_docs)
                    else:
                        new = old
                        shutil.rmtree(C.MEDIA_DIR / new, ignore_errors=True)
                    taken_docs.add(doc["slug"])
                    idmap[(kind, old)] = new
                    doc["id"] = new
                    _rewrite_doc(doc, old, new)
                    if not keep_links:
                        doc["remote"] = None
                        if kind == "course":
                            for ch in doc["data"]["chapters"]:
                                ch["remote_jid"] = ch["remote_url"] = None
                    C.save_doc(doc, touch=not keep_links)
                    result.append({"kind": kind, "title": doc["title"], "id": new})
                    if kind == "course":
                        pending_courses.append(new)
                else:
                    raise StudioError("Jenis item tidak dikenal: %s" % kind)
                # media
                mp = "media/%s/" % old
                for m in names:
                    if m.startswith(mp) and not m.endswith("/"):
                        t = C.MEDIA_DIR / idmap[(kind, old)] / m[len(mp):]
                        t.parent.mkdir(parents=True, exist_ok=True)
                        t.write_bytes(z.read(m))
            except (StudioError, KeyError, ValueError) as e:
                errors.append("%s '%s': %s" % (kind, it.get("title") or old, e if isinstance(e, StudioError) else "data paket rusak (%s)" % e))

    # sambungkan referensi course ke id baru
    for cid in pending_courses:
        doc = C.load_doc(cid, "course")
        for ch in doc["data"]["chapters"]:
            for e in ch["entries"]:
                e["ref"] = idmap.get((e["kind"], e["ref"]), e["ref"])
        C.save_doc(doc, touch=False)
    return {"imported": result, "errors": errors}
