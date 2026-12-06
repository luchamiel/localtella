"""LocalTella: servidor local (FastAPI) en http://127.0.0.1:5190"""
import ctypes, json, os, shutil, threading

if os.name == "nt":  # coordenadas de ratón en píxeles reales, igual que la captura de pantalla
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import clicklog, core

app = FastAPI(title="LocalTella")
STATIC = core.ROOT / "app" / "static"

# Trabajos que se quedaron a medias si el servidor se cerró.
for _p in core.list_projects():
    if _p["status"] == "processing":
        core.update(_p["id"], status="error", message="El procesado se interrumpió al cerrar el servidor")
    if (_p.get("export") or {}).get("status") == "running":
        core.update(_p["id"], export={**_p["export"], "status": "error", "error": "La exportación se interrumpió"})


def _get(pid):
    try:
        return core.load(pid)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "Proyecto no encontrado")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/projects")
def projects():
    return core.list_projects()


@app.post("/api/projects")
def new_project(body: dict = Body(default={})):
    return core.create(str(body.get("title", "")).strip()[:120])


@app.get("/api/projects/{pid}")
def project(pid: str):
    p = _get(pid)
    p["cuts"] = core.cut_ranges(p, core.transcript(pid)["words"]) if p["status"] == "ready" else []
    return p


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    _get(pid)
    core.delete(pid)
    return {"ok": True}


@app.get("/api/projects/{pid}/transcript")
def get_transcript(pid: str):
    _get(pid)
    return core.transcript(pid)


@app.get("/api/projects/{pid}/events")
def get_events(pid: str):
    _get(pid)
    f = core.DATA / pid / "events.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"screen": None, "events": []}


@app.post("/api/rec/start")
def rec_start(body: dict = Body(...)):
    _get(body.get("project_id"))
    try:
        clicklog.start(core.DATA / body["project_id"] / "events_raw.json")
        return {"ok": True, "clicks": True}
    except Exception as e:  # sin pynput se graba igual, solo sin registro de ratón
        return {"ok": True, "clicks": False, "error": str(e)}


@app.post("/api/rec/stop")
def rec_stop():
    return {"events": clicklog.stop()}


@app.post("/api/projects/{pid}/upload")
async def upload(pid: str, camera: UploadFile = File(...), screen: UploadFile | None = File(None), meta: str = Form("{}")):
    _get(pid)
    d = core.DATA / pid
    with open(d / "camera.webm", "wb") as f:
        shutil.copyfileobj(camera.file, f, 1024 * 1024)
    if screen is not None:
        with open(d / "screen.webm", "wb") as f:
            shutil.copyfileobj(screen.file, f, 1024 * 1024)
    datos = json.loads(meta or "{}")
    (d / "meta.json").write_text(json.dumps(datos), encoding="utf-8")
    core.update(pid, status="processing", message="Recibido. Procesando…")
    threading.Thread(target=core.process, args=(pid, datos), daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/import")
async def import_video(pid: str, camera: UploadFile | None = File(None), screen: UploadFile | None = File(None)):
    """Importa vídeos ya grabados: 'camera' es el vídeo principal (con tu voz) y 'screen', una grabación de pantalla."""
    _get(pid)
    if camera is None and screen is None:
        raise HTTPException(400, "Elige al menos un vídeo")
    d = core.DATA / pid
    for pista, up in (("camera", camera), ("screen", screen)):
        if up is not None:
            with open(d / f"{pista}.in", "wb") as f:
                shutil.copyfileobj(up.file, f, 1024 * 1024)
            if not core.tiene_video(d / f"{pista}.in") and not core.tiene_audio(d / f"{pista}.in"):
                (d / f"{pista}.in").unlink(missing_ok=True)
                raise HTTPException(400, f"{up.filename} no parece un vídeo")
    (d / "meta.json").write_text(json.dumps({"imported": True}), encoding="utf-8")
    core.update(pid, status="processing", message="Importado. Procesando…")
    threading.Thread(target=core.process, args=(pid, {"imported": True}), daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/reprocess")
def reprocess(pid: str):
    _get(pid)
    meta = json.loads((core.DATA / pid / "meta.json").read_text(encoding="utf-8"))
    threading.Thread(target=core.process, args=(pid, meta), daemon=True).start()
    return {"ok": True}


@app.put("/api/projects/{pid}/edit")
def edit(pid: str, body: dict = Body(...)):
    p = _get(pid)
    campos = {}
    if "title" in body:
        campos["title"] = str(body["title"]).strip()[:120] or p["title"]
    if "deleted" in body:
        campos["deleted"] = sorted({int(i) for i in body["deleted"]})
    if "silences" in body:
        campos["silences"] = [[float(a), float(b)] for a, b in body["silences"] if float(b) > float(a)]
    if "layout" in body:
        if body["layout"] not in core.LAYOUTS:
            raise HTTPException(400, "Diseño no válido")
        campos["layout"] = body["layout"]
    if "bubble" in body:
        b = body["bubble"]
        campos["bubble"] = {"corner": b.get("corner", "bl") if b.get("corner") in ("bl", "br", "tl", "tr") else "bl",
                            "size": min(0.45, max(0.15, float(b.get("size", 0.28))))}
    if "intro" in body:
        i = body["intro"]
        campos["intro"] = None if not i or not str(i.get("title", "")).strip() else {
            "title": str(i["title"]).strip()[:120], "subtitle": str(i.get("subtitle", "")).strip()[:160],
            "seconds": min(8.0, max(2.0, float(i.get("seconds", 3))))}
    if "outro" in body:
        o = body["outro"]
        campos["outro"] = None if not o else {"cta": o.get("cta") if isinstance(o, dict) else None,
                                               "url": o.get("url") if isinstance(o, dict) else None,
                                               "seconds": min(8.0, max(2.0, float(o.get("seconds", 4)) if isinstance(o, dict) else 4.0))}
    if "captions" in body:
        c = body["captions"] or {}
        campos["captions"] = {"enabled": bool(c.get("enabled")), "style": "bold" if c.get("style") == "bold" else "clean"}
    core.update(pid, **campos)
    return project(pid)


@app.post("/api/projects/{pid}/auto_zoom")
def auto_zoom(pid: str, body: dict = Body(default={})):
    _get(pid)
    zooms = core.compute_zooms(pid, float(body.get("scale", 1.8)), float(body.get("hold", 1.8))) if body.get("enabled", True) else []
    core.update(pid, zooms=zooms)
    return project(pid)


@app.post("/api/projects/{pid}/cut")
def cut(pid: str, body: dict = Body(...)):
    _get(pid)
    core.manual_cut(pid, body.get("ranges", []), bool(body.get("restore")))
    return project(pid)


@app.post("/api/projects/{pid}/clean")
def clean(pid: str):
    p = _get(pid)
    if p["status"] != "ready":
        raise HTTPException(409, "El proyecto aún se está procesando")
    core.clean(pid)
    return project(pid)


@app.post("/api/projects/{pid}/export")
def export(pid: str, body: dict = Body(default={})):
    p = _get(pid)
    if p["status"] != "ready":
        raise HTTPException(409, "El proyecto aún se está procesando")
    if (p.get("export") or {}).get("status") == "running":
        raise HTTPException(409, "Ya se está exportando")
    res = body.get("resolution", "1080")
    if res not in core.RESOLUCIONES:
        raise HTTPException(400, "Resolución no válida")
    core.update(pid, export={"status": "running", "progress": 0, "res": res, "file": None, "srt": None, "error": None})
    threading.Thread(target=core.export, args=(pid, res), daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/overlays")
def add_overlay(pid: str, body: dict = Body(...)):
    _get(pid)
    tipo = body.get("type")
    if tipo not in ("lower_third", "callout"):
        raise HTTPException(400, "Tipo de rótulo no válido")
    pr = body.get("props") or {}
    if tipo == "lower_third":
        props = {"title": str(pr.get("title", "")).strip()[:80], "subtitle": str(pr.get("subtitle", "")).strip()[:100],
                 "position": "right" if pr.get("position") == "right" else "left"}
        if not props["title"]:
            raise HTTPException(400, "El rótulo necesita un título")
    else:
        props = {"eyebrow": str(pr.get("eyebrow", "")).strip()[:40], "text": str(pr.get("text", "")).strip()[:120],
                 "position": pr.get("position") if pr.get("position") in ("tr", "tl", "br", "bl") else "tr"}
        if not props["text"]:
            raise HTTPException(400, "El destacado necesita un texto")
    core.add_overlay(pid, tipo, float(body.get("start", 0)), float(body.get("seconds", 4)), props)
    return project(pid)


@app.delete("/api/projects/{pid}/overlays/{oid}")
def delete_overlay(pid: str, oid: str):
    _get(pid)
    core.remove_overlay(pid, oid)
    return project(pid)


@app.post("/api/projects/{pid}/short")
def short(pid: str, body: dict = Body(...)):
    p = _get(pid)
    if p["status"] != "ready":
        raise HTTPException(409, "El proyecto aún se está procesando")
    if (p.get("export") or {}).get("status") == "running":
        raise HTTPException(409, "Ya se está exportando")
    a, b = float(body.get("start", 0)), float(body.get("end", 0))
    if b - a < 3:
        raise HTTPException(400, "El Short tiene que durar al menos 3 segundos")
    res = body.get("resolution", "1080")
    if res not in core.RES_VERTICAL:
        raise HTTPException(400, "Resolución no válida")
    sh = {"start": a, "end": b, "outro": bool(body.get("outro")), "captions": body.get("captions", True) is not False}
    core.update(pid, export={"status": "running", "progress": 0, "res": res, "kind": "short", "file": None, "srt": None, "error": None})
    threading.Thread(target=core.export, args=(pid, res, sh), daemon=True).start()
    return {"ok": True}


@app.get("/api/brand")
def get_brand():
    return core.brand()


@app.put("/api/brand")
def put_brand(body: dict = Body(...)):
    datos = {k: str(body[k]).strip()[:120] for k in core.BRAND_DEF if k in body}
    core.BRAND_FILE.write_text(json.dumps({**core.brand(), **datos}, ensure_ascii=False, indent=1), encoding="utf-8")
    return core.brand()


@app.get("/api/projects/{pid}/srt", response_class=PlainTextResponse)
def get_srt(pid: str):
    p = _get(pid)
    words = core.transcript(pid)["words"]
    return core.srt(p, words, core.keep_ranges(p, words))


app.mount("/media", StaticFiles(directory=core.DATA), name="media")
