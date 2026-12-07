"""Servidor MCP de LocalTella: editar las grabaciones desde Claude Code hablando.

Trabaja directamente sobre data/projects (los mismos archivos que la web), sin red.
Arranque (stdio): .venv/Scripts/python.exe app/mcp_server.py
"""
import sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastmcp import FastMCP  # noqa: E402

from app import core  # noqa: E402

mcp = FastMCP("localtella", instructions=(
    "LocalTella edita grabaciones de pantalla y cámara en local. Flujo típico: list_projects → get_transcript → "
    "remove_fillers / cut_ranges → set_layout → add_captions / auto_zoom → export → get_project para ver el progreso. "
    "Todos los tiempos que se pasan a cut_ranges son del vídeo ORIGINAL (los que da get_transcript)."))


def _proyecto(project_id: str) -> dict:
    try:
        return core.load(project_id)
    except (KeyError, FileNotFoundError):
        raise ValueError(f"No existe el proyecto {project_id}. Usa list_projects.")


def _listo(project_id: str) -> dict:
    p = _proyecto(project_id)
    if p["status"] != "ready":
        raise ValueError(f"El proyecto está en estado '{p['status']}' {p.get('message', '')}. Espera a que esté 'ready'.")
    return p


def _resumen(p: dict) -> dict:
    words = core.transcript(p["id"])["words"] if p["status"] == "ready" else []
    keep = core.keep_ranges(p, words) if words or p["duration"] else []
    return {
        "id": p["id"], "title": p["title"], "status": p["status"], "message": p.get("message", ""),
        "duration_original": p["duration"], "duration_final": round(sum(b - a for a, b in keep), 2),
        "cuts": len(core.cut_ranges(p, words)) if p["status"] == "ready" else 0,
        "layout": p["layout"], "bubble": p.get("bubble"), "has_screen": p["has_screen"], "has_camera": p["has_camera"],
        "captions": p.get("captions"), "zooms": len(p.get("zooms", [])), "intro": p.get("intro"), "outro": p.get("outro"),
        "overlays": p.get("overlays", []), "export": p.get("export"),
        "url_editor": f"http://127.0.0.1:5190/#/p/{p['id']}",
    }


@mcp.tool
def set_script(project_id: str, text: str) -> dict:
    """Guarda el guion que el usuario leyó y vuelve a transcribir el proyecto con él, para que nombres, marcas y
    términos técnicos salgan bien escritos. Lo ya borrado se conserva. Consulta get_project hasta 'ready'."""
    p = core.load(project_id)
    if p["status"] == "processing":
        raise ValueError("El proyecto se está procesando. Espera a que esté 'ready'.")
    core.set_guion(project_id, text)
    core.update(project_id, status="processing", message="Transcribiendo con el guion…")
    threading.Thread(target=core.retranscribir, args=(project_id,), daemon=True).start()
    return {"project_id": project_id, "status": "processing"}


@mcp.tool
def import_video(path: str, title: str = "", screen_path: str = "", script: str = "") -> dict:
    """Importa un vídeo que ya está en el ordenador (MP4, MOV, WEBM…) como proyecto nuevo: lo transcribe y lo deja
    listo para editar igual que una grabación. 'path' es el vídeo principal, con la voz (cámara o móvil). Si además
    hay una grabación de pantalla aparte, pásala en 'screen_path'. Si solo tienes una grabación de pantalla con voz,
    pásala en 'path'. Si el usuario lee un guion, pásalo en 'script': la transcripción lo usa para escribir bien
    nombres y términos. Procesa en segundo plano: consulta get_project hasta que el estado sea 'ready'."""
    rutas = [Path(r) for r in (path, screen_path) if r]
    for r in rutas:
        if not r.is_file():
            raise ValueError(f"No encuentro el archivo {r}")
    p = core.create(title.strip() or Path(path).stem)
    if script.strip():
        core.set_guion(p["id"], script)
    threading.Thread(target=core.import_files, args=(p["id"], path, screen_path or None), daemon=True).start()
    return {"project_id": p["id"], "status": "processing", "url_editor": f"http://127.0.0.1:5190/#/p/{p['id']}"}


@mcp.tool
def list_projects() -> list[dict]:
    """Lista las grabaciones (más recientes primero) con estado, duración original y final, diseño y exportación."""
    return [_resumen(p) for p in core.list_projects()]


@mcp.tool
def get_project(project_id: str) -> dict:
    """Estado de un proyecto: duración, cortes, diseño, subtítulos, zooms y progreso de la exportación."""
    return _resumen(_proyecto(project_id))


@mcp.tool
def get_transcript(project_id: str, show_times: bool = True) -> dict:
    """Transcripción por frases con tiempos del vídeo original. Las palabras ya cortadas salen entre ~~tachado~~.
    Úsala para decidir qué cortar con cut_ranges."""
    p = _listo(project_id)
    words = core.transcript(project_id)["words"]
    borrar = set(p["deleted"])
    frases, actual = [], []
    for w in words:
        actual.append(w)
        if w["w"].endswith((".", "?", "!")) or len(actual) >= 25:
            frases.append(actual)
            actual = []
    if actual:
        frases.append(actual)
    lineas = []
    for f in frases:
        texto = " ".join(f"~~{w['w']}~~" if w["i"] in borrar else w["w"] for w in f)
        lineas.append(f"[{f[0]['s']:.2f}-{f[-1]['e']:.2f}] {texto}" if show_times else texto)
    return {"duration": p["duration"], "text": "\n".join(lineas),
            "silences_detected": p["silence_candidates"], "cuts_applied": core.cut_ranges(p, words)}


@mcp.tool
def get_words(project_id: str, start: float = 0, end: float | None = None) -> list[dict]:
    """Palabras con su tiempo exacto (inicio 's', fin 'e', 'deleted') entre start y end, para cortar con precisión."""
    p = _listo(project_id)
    borrar = set(p["deleted"])
    fin = end if end is not None else p["duration"]
    return [{**w, "deleted": w["i"] in borrar} for w in core.transcript(project_id)["words"] if start <= w["s"] <= fin]


@mcp.tool
def remove_fillers(project_id: str) -> dict:
    """Limpia el vídeo: corta muletillas (eh, em, o sea…) y silencios largos sin cortar nunca voz."""
    antes = _listo(project_id)
    p = core.clean(project_id)
    return {"muletillas_cortadas": len(p["deleted"]) - len(antes["deleted"]), "silencios_cortados": len(p["silences"]),
            **_resumen(p)}


@mcp.tool
def cut_ranges(project_id: str, ranges: list[list[float]], restore: bool = False) -> dict:
    """Corta tramos [inicio, fin] en segundos del vídeo original. Con restore=True los recupera
    (deshace cortes, muletillas o silencios que solapen esos tramos)."""
    _listo(project_id)
    return _resumen(core.manual_cut(project_id, ranges, restore))


@mcp.tool
def set_layout(project_id: str, layout: str, bubble_corner: str | None = None, bubble_size: float | None = None) -> dict:
    """Diseño del vídeo: 'screen' (solo pantalla), 'camera' (solo cámara), 'bubble' (pantalla con burbuja de cámara)
    o 'split' (pantalla dividida). Burbuja: esquina 'bl','br','tl','tr' y tamaño 0.15-0.45 (fracción del alto)."""
    p = _proyecto(project_id)
    if layout not in core.LAYOUTS:
        raise ValueError(f"Diseño no válido. Opciones: {', '.join(core.LAYOUTS)}")
    necesita = {"screen": p["has_screen"], "camera": p["has_camera"], "bubble": p["has_screen"] and p["has_camera"],
                "split": p["has_screen"] and p["has_camera"]}
    if not necesita[layout]:
        raise ValueError("Esta grabación no tiene las pistas necesarias para ese diseño")
    bubble = dict(p.get("bubble") or {"corner": "bl", "size": 0.28})
    if bubble_corner in ("bl", "br", "tl", "tr"):
        bubble["corner"] = bubble_corner
    if bubble_size is not None:
        bubble["size"] = min(0.45, max(0.15, float(bubble_size)))
    return _resumen(core.update(project_id, layout=layout, bubble=bubble))


@mcp.tool
def add_captions(project_id: str, enabled: bool = True, style: str = "clean") -> dict:
    """Subtítulos quemados en el vídeo al exportar. style: 'clean' (frase normal) o 'bold' (mayúsculas grandes,
    estilo redes). El SRT se genera siempre aparte."""
    _listo(project_id)
    return _resumen(core.update(project_id, captions={"enabled": enabled, "style": "bold" if style == "bold" else "clean"}))


@mcp.tool
def enhance(project_id: str, enabled: bool = True) -> dict:
    """Mejora al exportar (activada por defecto): quita ruido y eco de la voz con IA local (DeepFilterNet), ecualiza
    la voz y da color y nitidez a la cámara. enabled=False exporta el audio y la imagen originales."""
    _listo(project_id)
    return _resumen(core.update(project_id, enhance=bool(enabled)))


@mcp.tool
def effects(project_id: str, auto: bool = False, punch: bool | None = None, sfx: bool | None = None,
            music: str | None = None, music_vol: float | None = None) -> dict:
    """Efectos estilo redes. auto=True pone iconos en las palabras clave (web, automatización, Excel, Gmail…), zoom de
    cara a saltos, sonidos y la primera pista de la carpeta «musica». Después se puede ajustar: punch (zoom de cara),
    sfx (pop/whoosh), music (nombre del archivo en «musica», "" = sin música), music_vol (0-1). Los iconos se quitan con
    remove_overlay. Devuelve también las pistas disponibles."""
    _listo(project_id)
    if auto:
        core.auto_efectos(project_id)
    ef = {**core.EFECTOS_DEF, **(core.load(project_id).get("effects") or {})}
    if punch is not None:
        ef["punch"] = bool(punch)
    if sfx is not None:
        ef["sfx"] = bool(sfx)
    if music is not None:
        if music and music not in core.pistas_musica():
            raise ValueError(f"No existe la pista «{music}». Disponibles: {core.pistas_musica()}")
        ef["music"] = music
    if music_vol is not None:
        ef["music_vol"] = min(1.0, max(0.0, float(music_vol)))
    r = _resumen(core.update(project_id, effects=ef))
    return {**r, "effects": ef, "music_available": core.pistas_musica()}


@mcp.tool
def auto_zoom(project_id: str, enabled: bool = True, scale: float = 1.8, hold: float = 1.8) -> dict:
    """Zooms automáticos sobre la pantalla en cada clic registrado durante la grabación. scale = aumento (1.3-2.5),
    hold = segundos que se mantiene tras el clic. enabled=False los quita."""
    _listo(project_id)
    zooms = core.compute_zooms(project_id, min(2.5, max(1.2, scale)), max(0.8, hold)) if enabled else []
    res = _resumen(core.update(project_id, zooms=zooms))
    res["zoom_detalle"] = zooms
    if enabled and not zooms:
        res["aviso"] = "No hay clics registrados en la pantalla grabada (o se grabó una ventana o pestaña en vez de la pantalla entera)."
    return res


@mcp.tool
def export(project_id: str, resolution: str = "1080") -> dict:
    """Exporta el MP4 (resolution '1080' o '4k') y el SRT. Arranca en segundo plano: consulta get_project para ver
    el progreso y la ruta del archivo."""
    p = _listo(project_id)
    if resolution not in core.RESOLUCIONES:
        raise ValueError("resolution debe ser '1080' o '4k'")
    if (p.get("export") or {}).get("status") == "running":
        raise ValueError("Ya hay una exportación en marcha")
    core.update(project_id, export={"status": "running", "progress": 0, "res": resolution, "file": None, "srt": None,
                                    "error": None})
    threading.Thread(target=core.export, args=(project_id, resolution), daemon=True).start()
    return {"started": True, "carpeta": str(core.DATA / project_id), **_resumen(core.load(project_id))}


@mcp.tool
def set_intro(project_id: str, title: str, subtitle: str = "", seconds: float = 3, enabled: bool = True) -> dict:
    """Cartela de entrada con la marca Michel AI Solutions (plantilla Remotion), antes del vídeo. enabled=False la quita."""
    _proyecto(project_id)
    intro = {"title": title.strip()[:120], "subtitle": subtitle.strip()[:160], "seconds": min(8.0, max(2.0, seconds))}         if enabled and title.strip() else None
    return _resumen(core.update(project_id, intro=intro))


@mcp.tool
def set_outro(project_id: str, enabled: bool = True, cta: str | None = None, url: str | None = None, seconds: float = 4) -> dict:
    """Cartela de cierre con la marca: nombre, llamada a la acción y web. Sin cta/url usa los de la marca (set_brand)."""
    _proyecto(project_id)
    outro = {"cta": cta, "url": url, "seconds": min(8.0, max(2.0, seconds))} if enabled else None
    return _resumen(core.update(project_id, outro=outro))


@mcp.tool
def add_lower_third(project_id: str, start: float, title: str, subtitle: str = "", seconds: float = 4,
                    position: str = "left") -> dict:
    """Rótulo (lower third) con la marca que aparece en el segundo `start` del vídeo ORIGINAL: nombre y cargo,
    tema de la sección, etc. position: 'left' o 'right'."""
    _listo(project_id)
    if not title.strip():
        raise ValueError("El rótulo necesita un título")
    o = core.add_overlay(project_id, "lower_third", start, seconds,
                         {"title": title.strip()[:80], "subtitle": subtitle.strip()[:100],
                          "position": "right" if position == "right" else "left"})
    return {"overlay": o, **_resumen(core.load(project_id))}


@mcp.tool
def add_callout(project_id: str, start: float, text: str, eyebrow: str = "", seconds: float = 4,
                position: str = "tr") -> dict:
    """Destacado (dato, cifra o idea clave) en una esquina desde el segundo `start` del vídeo ORIGINAL.
    position: 'tr', 'tl', 'br' o 'bl'. eyebrow = etiqueta pequeña encima (p. ej. 'DATO CLAVE')."""
    _listo(project_id)
    if not text.strip():
        raise ValueError("El destacado necesita un texto")
    o = core.add_overlay(project_id, "callout", start, seconds,
                         {"eyebrow": eyebrow.strip()[:40], "text": text.strip()[:120],
                          "position": position if position in ("tr", "tl", "br", "bl") else "tr"})
    return {"overlay": o, **_resumen(core.load(project_id))}


@mcp.tool
def remove_overlay(project_id: str, overlay_id: str) -> dict:
    """Quita un rótulo o destacado (los ids salen en get_project → overlays)."""
    _proyecto(project_id)
    return _resumen(core.remove_overlay(project_id, overlay_id))


@mcp.tool
def export_short(project_id: str, start: float, end: float, resolution: str = "1080", captions: bool = True,
                 outro: bool = False) -> dict:
    """Short vertical 9:16 (TikTok, Reels, YouTube Shorts) del tramo [start, end] del vídeo ORIGINAL, con los cortes,
    zooms y rótulos que caigan dentro. Pantalla+cámara se apilan (cámara arriba). Subtítulos grandes por defecto.
    Para elegir buenos tramos lee get_transcript: busca 20-60 s con un gancho fuerte al principio."""
    p = _listo(project_id)
    if end - start < 3:
        raise ValueError("El Short tiene que durar al menos 3 segundos")
    if resolution not in core.RES_VERTICAL:
        raise ValueError("resolution debe ser '1080' o '4k'")
    if (p.get("export") or {}).get("status") == "running":
        raise ValueError("Ya hay una exportación en marcha")
    core.update(project_id, export={"status": "running", "progress": 0, "res": resolution, "kind": "short", "file": None,
                                    "srt": None, "error": None})
    threading.Thread(target=core.export, args=(project_id, resolution,
                                               {"start": start, "end": end, "outro": outro, "captions": captions}),
                     daemon=True).start()
    return {"started": True, "carpeta": str(core.DATA / project_id)}


@mcp.tool
def set_brand(brand: str | None = None, eyebrow: str | None = None, cta: str | None = None, url: str | None = None) -> dict:
    """Datos de marca que usan la intro y el cierre: nombre, etiqueta superior, llamada a la acción y web."""
    datos = {k: v for k, v in {"brand": brand, "eyebrow": eyebrow, "cta": cta, "url": url}.items() if v is not None}
    import json
    core.BRAND_FILE.write_text(json.dumps({**core.brand(), **datos}, ensure_ascii=False, indent=1), encoding="utf-8")
    return core.brand()


if __name__ == "__main__":
    mcp.run()
