"""Lógica de LocalTella: proyectos, procesado, transcripción, cortes y exportación.
Todo corre en local: ffmpeg, faster-whisper en la GPU y auto-editor."""
import difflib, hashlib, json, os, re, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "projects"
DATA.mkdir(parents=True, exist_ok=True)
FF = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
AUTO_EDITOR = str(Path(sys.executable).parent / ("auto-editor.exe" if os.name == "nt" else "auto-editor"))
FPS = 30
RESOLUCIONES = {"1080": (1920, 1080), "4k": (3840, 2160)}
LAYOUTS = ("screen", "camera", "bubble", "split")
_lock = threading.Lock()

# Muletillas: palabras sueltas y expresiones de dos palabras.
MULETILLAS = {"eh", "ehh", "ehm", "em", "emm", "ehmm", "mm", "mmm", "hm", "hmm", "ah", "ahh", "uh", "um", "umm", "eeh", "eem"}
MULETILLAS_DOBLES = {("o", "sea"), ("en", "plan"), ("pues", "nada")}


# ---------- proyectos ----------

def clave() -> str:
    """Clave para entrar desde fuera del PC (la web de Vercel). Se crea la primera vez en data/clave.txt."""
    f = ROOT / "data" / "clave.txt"
    if not f.exists() or not f.read_text(encoding="utf-8").strip():
        import secrets
        f.write_text(secrets.token_urlsafe(16), encoding="utf-8")
    return f.read_text(encoding="utf-8").strip()


def _pdir(pid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9]{8}", pid or ""):
        raise KeyError(pid)
    d = DATA / pid
    if not d.is_dir():
        raise KeyError(pid)
    return d


def _reintentar(fn, veces=40):
    """En Windows, leer o reemplazar un archivo que otro proceso (web o MCP) está tocando falla un instante."""
    for k in range(veces):
        try:
            return fn()
        except (PermissionError, json.JSONDecodeError):
            if k == veces - 1:
                raise
            time.sleep(0.05)


def _leer(path: Path) -> dict:
    return _reintentar(lambda: json.loads(path.read_text(encoding="utf-8")))


def _escribir(path: Path, p: dict):
    tmp = path.with_name(f"project.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    _reintentar(lambda: os.replace(tmp, path))


def load(pid: str) -> dict:
    return _leer(_pdir(pid) / "project.json")


def save(p: dict) -> dict:
    with _lock:
        _escribir(_pdir(p["id"]) / "project.json", p)
    return p


def update(pid: str, **campos) -> dict:
    with _lock:
        path = _pdir(pid) / "project.json"
        p = _leer(path)
        p.update(campos)
        p["updated"] = time.time()
        _escribir(path, p)
    return p


def create(title: str) -> dict:
    pid = uuid.uuid4().hex[:8]
    (DATA / pid).mkdir(parents=True)
    p = {"id": pid, "title": title or "Grabación sin título", "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
         "status": "recording", "message": "", "has_screen": False, "has_camera": False, "duration": 0,
         "screen_size": None, "layout": "bubble", "bubble": {"corner": "bl", "size": 0.28},
         "deleted": [], "silences": [], "silence_candidates": [], "manual_cuts": [],
         "captions": {"enabled": False, "style": "clean"}, "zooms": [], "export": None,
         "intro": None, "outro": None, "overlays": []}
    return save(p)


def list_projects() -> list:
    out = []
    for d in sorted(DATA.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        f = d / "project.json"
        if f.exists():
            try:
                out.append(_leer(f))
            except (json.JSONDecodeError, PermissionError):
                continue
    return out


def delete(pid: str):
    shutil.rmtree(_pdir(pid))


def transcript(pid: str) -> dict:
    f = _pdir(pid) / "transcript.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"words": []}


# ---------- ffmpeg ----------

def _run(args, cwd=None):
    r = subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-1500:] or "ffmpeg falló")


def duracion(path: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def tiene_video(path: Path) -> bool:
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v", "-show_entries", "stream=index", "-of", "csv=p=0",
                        str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def tiene_audio(path: Path) -> bool:
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
                        str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def fuente(d: Path, pista: str) -> Path | None:
    """Archivo original de una pista: grabado en el navegador (.webm) o importado (.in)."""
    return next((d / f"{pista}{ext}" for ext in (".webm", ".in") if (d / f"{pista}{ext}").exists()), None)


# ---------- importar vídeos ----------

def import_files(pid: str, camera: Path | str | None = None, screen: Path | str | None = None) -> None:
    """Copia vídeos que ya existen (MP4, MOV, WEBM…) como pistas del proyecto y los procesa igual que una grabación."""
    if not camera and not screen:
        raise ValueError("Falta el vídeo que quieres importar")
    d = _pdir(pid)
    try:
        update(pid, status="processing", message="Copiando el vídeo…")
        for pista, origen in (("camera", camera), ("screen", screen)):
            if origen:
                origen = Path(origen)
                if not origen.is_file():
                    raise FileNotFoundError(f"No encuentro el archivo {origen}")
                if not tiene_video(origen) and not tiene_audio(origen):
                    raise ValueError(f"{origen.name} no parece un vídeo")
                shutil.copyfile(origen, d / f"{pista}.in")
    except Exception as e:
        update(pid, status="error", message=f"Error al importar: {e}")
        return
    meta = {"imported": True}
    (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    update(pid, status="processing", message="Importado. Procesando…")
    process(pid, meta)


# ---------- procesado tras grabar ----------

def process(pid: str, meta: dict):
    """Normaliza las pistas, alinea su inicio, transcribe y detecta silencios."""
    d = _pdir(pid)
    try:
        update(pid, status="processing", message="Preparando las pistas…")
        src_s, src_c = fuente(d, "screen"), fuente(d, "camera")
        t_scr = (meta.get("screenStart") or 0) if src_s else None
        t_cam = (meta.get("cameraStart") or 0) if src_c else None
        base = max([t for t in (t_scr, t_cam) if t is not None], default=0)
        vf = f"fps={FPS},scale=trunc(iw/2)*2:trunc(ih/2)*2"
        has_screen = src_s is not None and tiene_video(src_s)
        trim = max(0.0, (base - t_scr) / 1000) if src_s else 0.0
        if has_screen:
            _run(["-fflags", "+genpts", "-i", str(src_s), "-ss", f"{trim:.3f}", "-an", "-vf", vf,
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(d / "screen.mp4")])
        trim_c = max(0.0, (base - t_cam) / 1000) if src_c else 0.0
        has_camera = src_c is not None and tiene_video(src_c)
        if has_camera:
            _run(["-fflags", "+genpts", "-i", str(src_c), "-ss", f"{trim_c:.3f}", "-an", "-vf", vf,
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(d / "camera.mp4")])
        # La voz sale de la cámara; si no tiene audio (o no hay cámara), de la pantalla.
        voz = next(((f, t) for f, t in ((src_c, trim_c), (src_s, trim)) if f is not None and tiene_audio(f)), None)
        if voz is None:
            raise RuntimeError("ningún archivo tiene audio. LocalTella necesita tu voz para transcribir y editar.")
        _run(["-i", str(voz[0]), "-ss", f"{voz[1]:.3f}", "-vn", "-ac", "1", "-ar", "48000",
              "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(d / "audio.m4a")])
        durs = [duracion(d / f) for f in ("screen.mp4", "camera.mp4", "audio.m4a") if (d / f).exists()]
        dur = round(min(durs), 3)

        # Registro de ratón: pasar de reloj del servidor a tiempo de vídeo.
        raw = d / "events_raw.json"
        if raw.exists() and has_screen:
            ev = json.loads(raw.read_text(encoding="utf-8"))
            desfase = (meta.get("clickLogStart", t_scr) - t_scr) / 1000 - max(0.0, (base - t_scr) / 1000)
            ev["events"] = [{**e, "t": round(e["t"] + desfase, 3)} for e in ev["events"] if 0 <= e["t"] + desfase <= dur]
            (d / "events.json").write_text(json.dumps(ev), encoding="utf-8")

        update(pid, has_screen=has_screen, has_camera=has_camera, duration=dur,
               screen_size=meta.get("screenSize"), layout="bubble" if has_screen and has_camera else ("screen" if has_screen else "camera"),
               message="Transcribiendo con Whisper (GPU)…")
        words = transcribe(d / "audio.m4a", guion(pid))
        (d / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
        update(pid, message="Buscando silencios…")
        update(pid, silence_candidates=sin_palabras([c for c in detect_silences(d / "audio.m4a") if c[0] < dur], words),
               status="ready", message="")
    except Exception as e:  # el error se muestra en la interfaz
        update(pid, status="error", message=f"Error al procesar: {e}")


# ---------- transcripción ----------

_modelo = None
_gpu = threading.Lock()


def _dlls_cuda():
    if os.name != "nt":
        return
    import site
    for sp in site.getsitepackages():
        for sub in ("cublas", "cudnn"):
            dd = os.path.join(sp, "nvidia", sub, "bin")
            if os.path.isdir(dd):
                os.add_dll_directory(dd)
                os.environ["PATH"] = dd + os.pathsep + os.environ["PATH"]


def _get_model():
    global _modelo
    if _modelo is None:
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from faster_whisper import WhisperModel
        try:
            _dlls_cuda()
            m = WhisperModel("large-v3-turbo", device="cuda", compute_type="int8_float16")
            import numpy as np
            list(m.transcribe(np.zeros(16000, dtype=np.float32), language="es")[0])
            _modelo = m
        except Exception:
            _modelo = WhisperModel("small", device="cpu", compute_type="int8")
    return _modelo


FANTASMAS = ("gracias por ver", "subtítulos realizados por", "suscríbete", "amara.org", "gracias por su atención")


def _fantasma(seg) -> bool:
    """Whisper a veces inventa frases en silencios o ruido: se descartan."""
    t = seg.text.lower()
    if any(f in t for f in FANTASMAS) and (seg.avg_logprob < -0.25 or seg.no_speech_prob > 0.2):
        return True
    return seg.no_speech_prob > 0.6 and seg.avg_logprob < -0.8


def transcribe(audio: Path, texto_guion: str = "") -> list:
    # Con guion, Whisper lo recibe como contexto (sus primeras palabras caben en el prompt) y después se
    # corrige cada palabra contra el guion. Sin guion, el prompt le enseña a escribir las muletillas.
    prompt = "Eh, em, o sea, mmm… bueno, vale. Transcripción literal con muletillas."
    if texto_guion.strip():
        prompt = "Eh, em… " + " ".join(texto_guion.split()[:120])
    with _gpu:
        segs, _ = _get_model().transcribe(
            str(audio), language="es", word_timestamps=True, vad_filter=True, condition_on_previous_text=False,
            initial_prompt=prompt)
        words = []
        for s in segs:
            if _fantasma(s):
                continue
            for w in s.words or []:
                if w.word.strip():
                    words.append({"i": len(words), "w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)})
    return ajustar_a_guion(words, texto_guion)


def guion(pid: str) -> str:
    f = _pdir(pid) / "guion.txt"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def set_guion(pid: str, texto: str):
    (_pdir(pid) / "guion.txt").write_text(texto or "", encoding="utf-8")


def ajustar_a_guion(words: list, texto_guion: str) -> list:
    """Corrige lo que Whisper oyó mal usando el guion, sin tocar los tiempos ni las muletillas.
    Las palabras que coinciden toman la ortografía del guion; los tramos cortos que no coinciden se sustituyen
    por las palabras del guion repartidas en el mismo tiempo; lo que dijiste fuera del guion se queda tal cual."""
    g = texto_guion.split()
    if not g or not words:
        return words
    a, b = [_norm(w["w"]) for w in words], [_norm(x) for x in g]
    res = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        tramo = words[i1:i2]
        n, m = i2 - i1, j2 - j1
        if op == "equal":
            res += [{**w, "w": g[j1 + k]} for k, w in enumerate(tramo)]
        elif (op == "replace" and n <= 6 and m <= 6 and m <= 2 * n and n <= 2 * m
              and not any(x in MULETILLAS for x in a[i1:i2])):
            s0, e0 = tramo[0]["s"], tramo[-1]["e"]
            pesos = [len(x) + 1 for x in g[j1:j2]]
            t = s0
            for x, pz in zip(g[j1:j2], pesos):
                fin = t + (e0 - s0) * pz / sum(pesos)
                res.append({"w": x, "s": round(t, 3), "e": round(fin, 3)})
                t = fin
        else:  # palabras dichas fuera del guion ("delete") se quedan; las del guion no dichas ("insert") no
            res += tramo
    return [{**w, "i": k} for k, w in enumerate(res)]


def retranscribir(pid: str):
    """Vuelve a transcribir con el guion actual sin perder lo ya editado (las palabras borradas se mapean por tiempo)."""
    d = _pdir(pid)
    try:
        p = update(pid, status="processing", message="Transcribiendo con el guion…")
        viejas = transcript(pid)["words"]
        borr = [(w["s"], w["e"]) for w in viejas if w["i"] in set(p.get("deleted") or [])]
        words = transcribe(d / "audio.m4a", guion(pid))
        (d / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
        nuevas = [w["i"] for w in words if any(s <= (w["s"] + w["e"]) / 2 <= e for s, e in borr)]
        update(pid, deleted=nuevas, silence_candidates=sin_palabras(detect_silences(d / "audio.m4a"), words),
               status="ready", message="")
    except Exception as e:
        update(pid, status="error", message=f"Error al transcribir: {e}")


def sin_palabras(silencios: list, words: list, minimo=0.4) -> list:
    """Quita de cada silencio los tramos donde Whisper oye una palabra (nunca cortar voz)."""
    res = []
    for a, b in silencios:
        trozos = [[a, b]]
        for w in words:
            if w["e"] <= a or w["s"] >= b:
                continue
            nuevos = []
            for x, y in trozos:
                if w["e"] <= x or w["s"] >= y:
                    nuevos.append([x, y])
                    continue
                if w["s"] - 0.05 > x:
                    nuevos.append([x, w["s"] - 0.05])
                if w["e"] + 0.05 < y:
                    nuevos.append([w["e"] + 0.05, y])
            trozos = nuevos
        res += [[round(x, 3), round(y, 3)] for x, y in trozos if y - x >= minimo]
    return res


def detect_silences(audio: Path, minimo=0.6) -> list:
    """Tramos de silencio de auto-editor (export v1: velocidad 99999 = silencio)."""
    out = audio.with_name("silences_ae.json")
    r = subprocess.run([AUTO_EDITOR, str(audio), "--export", "v1", "--margin", "0.15s", "--no-open", "-o", str(out)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not out.exists():
        return []
    data = json.loads(out.read_text(encoding="utf-8"))
    num, den = (int(x) for x in data.get("timebase", "30/1").split("/"))
    tb = num / den
    res = []
    for a, b, vel in data.get("chunks", []):
        if vel >= 99999 and (b - a) / tb >= minimo:
            res.append([round(a / tb, 3), round(b / tb, 3)])
    return res


# ---------- edición ----------

def _norm(w: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]", "", w.lower())


def find_fillers(words: list) -> list:
    idx = []
    for k, w in enumerate(words):
        n = _norm(w["w"])
        if n in MULETILLAS:
            idx.append(w["i"])
        elif k + 1 < len(words) and (n, _norm(words[k + 1]["w"])) in MULETILLAS_DOBLES:
            idx += [w["i"], words[k + 1]["i"]]
    return sorted(set(idx))


def clean(pid: str) -> dict:
    p = load(pid)
    words = transcript(pid)["words"]
    deleted = sorted(set(p["deleted"]) | set(find_fillers(words)))
    return update(pid, deleted=deleted, silences=sin_palabras(p["silence_candidates"], words))


def cut_ranges(p: dict, words: list) -> list:
    """Rangos [inicio, fin] que se eliminan: palabras tachadas + silencios aplicados."""
    borrar = set(p["deleted"])
    cuts = [list(s) for s in p["silences"]] + [list(c) for c in p.get("manual_cuts", [])]
    k = 0
    while k < len(words):
        if words[k]["i"] in borrar:
            j = k
            while j + 1 < len(words) and words[j + 1]["i"] in borrar:
                j += 1
            ini = words[k]["s"] - 0.02
            if k > 0:
                ini = max(ini, words[k - 1]["e"] + 0.01)
            fin = words[j + 1]["s"] - 0.04 if j + 1 < len(words) else min(words[j]["e"] + 0.25, p["duration"])
            cuts.append([max(0.0, ini), max(ini, fin)])
            k = j + 1
        else:
            k += 1
    cuts.sort()
    merged = []
    for a, b in cuts:
        if merged and a <= merged[-1][1] + 0.05:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [[round(a, 3), round(b, 3)] for a, b in merged if b - a >= 0.08]


def keep_ranges(p: dict, words: list) -> list:
    keep, t = [], 0.0
    for a, b in cut_ranges(p, words):
        if a > t:
            keep.append([t, a])
        t = max(t, b)
    if p["duration"] > t:
        keep.append([t, p["duration"]])
    return [[round(a, 3), round(b, 3)] for a, b in keep if b - a > 0.05]


def remap(t: float, keep: list):
    """Tiempo original → tiempo en el vídeo editado (None si cae en un corte)."""
    acc = 0.0
    for a, b in keep:
        if a <= t <= b:
            return acc + t - a
        acc += b - a
    return None


def srt(p: dict, words: list, keep: list, offset: float = 0.0) -> str:
    borrar = set(p["deleted"])
    vivos = []
    for w in words:
        if w["i"] in borrar:
            continue
        s, e = remap(w["s"], keep), remap(min(w["e"], p["duration"]), keep)
        if s is not None and e is not None:
            vivos.append({"w": w["w"], "s": s, "e": max(e, s + 0.05)})
    bloques, actual = [], []
    for w in vivos:
        if actual and (len(" ".join(x["w"] for x in actual + [w])) > 42 or w["s"] - actual[-1]["e"] > 0.7):
            bloques.append(actual)
            actual = []
        actual.append(w)
        if w["w"].endswith((".", "?", "!")):
            bloques.append(actual)
            actual = []
    if actual:
        bloques.append(actual)

    def ts(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "\n".join(f"{n}\n{ts(b[0]['s'] + offset)} --> {ts(b[-1]['e'] + 0.1 + offset)}\n{' '.join(x['w'] for x in b)}\n"
                     for n, b in enumerate(bloques, 1))


def manual_cut(pid: str, ranges: list, restore: bool = False) -> dict:
    """Corta (o recupera) tramos de tiempo del vídeo original. Tacha también las palabras que caen dentro."""
    p = load(pid)
    words = transcript(pid)["words"]
    rangos = [[max(0.0, float(a)), min(p["duration"], float(b))] for a, b in ranges if float(b) > float(a)]
    dentro = {w["i"] for w in words for a, b in rangos if w["s"] >= a - 0.05 and w["e"] <= b + 0.05}
    solapa = lambda x, y: any(x < b and y > a for a, b in rangos)
    if restore:
        return update(pid, deleted=sorted(set(p["deleted"]) - dentro),
                      manual_cuts=[c for c in p.get("manual_cuts", []) if not solapa(*c)],
                      silences=[c for c in p["silences"] if not solapa(*c)])
    return update(pid, deleted=sorted(set(p["deleted"]) | dentro),
                  manual_cuts=sorted(p.get("manual_cuts", []) + [[round(a, 3), round(b, 3)] for a, b in rangos]))


def compute_zooms(pid: str, escala: float = 1.8, mantener: float = 1.8) -> list:
    """Zooms a partir de los clics registrados (tiempo del vídeo original, centro normalizado 0-1)."""
    p = load(pid)
    f = _pdir(pid) / "events.json"
    if not f.exists():
        return []
    ev = json.loads(f.read_text(encoding="utf-8"))
    sw, sh = (ev.get("screen") or {}).get("w"), (ev.get("screen") or {}).get("h")
    if not sw or not sh:
        return []
    clics = [(e["t"], e["x"] / sw, e["y"] / sh) for e in ev["events"] if e["type"] == "click"]
    clics = [c for c in clics if 0 <= c[1] <= 1 and 0 <= c[2] <= 1]
    zooms = []
    for t, x, y in sorted(clics):
        z = zooms[-1] if zooms else None
        if z and t - 0.3 <= z["end"] + 0.5 and abs(x - z["cx"]) < 0.25 and abs(y - z["cy"]) < 0.25:
            z["end"] = min(p["duration"], t + mantener)
            z["n"] += 1
            z["cx"] += (x - z["cx"]) / z["n"]
            z["cy"] += (y - z["cy"]) / z["n"]
            continue
        if z and z["end"] > t - 0.35:
            z["end"] = t - 0.35
        zooms.append({"start": max(0.0, t - 0.5), "end": min(p["duration"], t + mantener), "cx": x, "cy": y,
                      "scale": escala, "n": 1})
    return [{k: round(v, 3) if isinstance(v, float) else v for k, v in z.items() if k != "n"}
            for z in zooms if z["end"] - z["start"] >= 0.6]


def _remap_borde(t: float, keep: list) -> float:
    acc = 0.0
    for a, b in keep:
        if t < a:
            return acc
        if t <= b:
            return acc + t - a
        acc += b - a
    return acc


def map_zooms(zooms: list, keep: list) -> list:
    out = []
    for z in zooms:
        a, b = _remap_borde(z["start"], keep), _remap_borde(z["end"], keep)
        if b - a >= 0.9:
            out.append({**z, "start": a, "end": b})
    return out


def tamano(video: Path) -> tuple[int, int]:
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
    return w, h


def zoom_filter(zooms: list, screen: Path) -> str:
    """zoompan con entrada y salida suaves; 'it' es el tiempo ya editado."""
    w, h = tamano(screen)
    env = []
    for z in zooms:
        a, b = z["start"], z["end"]
        rampa = min(0.45, (b - a) / 3)
        u = f"(clip((it-{a:.3f})/{rampa:.3f},0,1)*clip(({b:.3f}-it)/{rampa:.3f},0,1))"
        env.append((f"({u}*{u}*(3-2*{u}))", z))
    zexp = "1+" + "+".join(f"{z['scale'] - 1:.3f}*{e}" for e, z in env)
    cx = "0.5+" + "+".join(f"{z['cx'] - 0.5:.4f}*{e}" for e, z in env)
    cy = "0.5+" + "+".join(f"{z['cy'] - 0.5:.4f}*{e}" for e, z in env)
    return (f"zoompan=z='{zexp}':x='clip(({cx})*iw-iw/zoom/2,0,iw-iw/zoom)':"
            f"y='clip(({cy})*ih-ih/zoom/2,0,ih-ih/zoom)':d=1:s={w}x{h}:fps={FPS}")


def _bloques(p: dict, words: list, keep: list, max_chars: int) -> list:
    borrar = set(p["deleted"])
    vivos = []
    for w in words:
        if w["i"] in borrar:
            continue
        s, e = remap(w["s"], keep), remap(min(w["e"], p["duration"]), keep)
        if s is not None and e is not None:
            vivos.append({"w": w["w"], "s": s, "e": max(e, s + 0.05)})
    bloques, actual = [], []
    for w in vivos:
        if actual and (len(" ".join(x["w"] for x in actual + [w])) > max_chars or w["s"] - actual[-1]["e"] > 0.7):
            bloques.append(actual)
            actual = []
        actual.append(w)
        if w["w"].endswith((".", "?", "!")):
            bloques.append(actual)
            actual = []
    if actual:
        bloques.append(actual)
    return bloques


def ass(p: dict, words: list, keep: list, W: int, H: int, estilo: str = "clean") -> str:
    grande = estilo == "bold"
    tam = int(min(W, H) * (0.068 if grande else 0.05))
    cab = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\n\n"
           "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
           "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n"
           f"Style: Sub,Arial,{tam},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,"
           f"{max(2, tam // 14)},0,2,{int(W * 0.08)},{int(W * 0.08)},{int(H * (0.15 if H > W else 0.06))},1\n\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    def ts(t):
        cs = int(round(t * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"

    lineas = []
    for b in _bloques(p, words, keep, 22 if grande else 42):
        if not grande:
            lineas.append(f"Dialogue: 0,{ts(b[0]['s'])},{ts(b[-1]['e'] + 0.1)},Sub,,0,0,0,,{' '.join(x['w'] for x in b)}")
            continue
        # Estilo redes: la palabra que se está diciendo se ilumina en amarillo.
        for j, x in enumerate(b):
            ini = b[0]["s"] if j == 0 else x["s"]
            fin = b[j + 1]["s"] if j + 1 < len(b) else b[-1]["e"] + 0.1
            texto = " ".join(("{\\c&H004AD5FF&}" + y["w"].upper() + "{\\c&H00FFFFFF&}") if k == j else y["w"].upper()
                             for k, y in enumerate(b))
            lineas.append(f"Dialogue: 0,{ts(ini)},{ts(max(fin, ini + 0.02))},Sub,,0,0,0,,{texto}")
    return cab + "\n".join(lineas) + "\n"


# ---------- mejora de audio e imagen ----------

DF_URL = "https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/deep-filter-0.5.6-x86_64-pc-windows-msvc.exe"
# Imagen de cámara: quita grano, un poco más de contraste y color, y nitidez.
MEJORA_CAMARA = "hqdn3d=1.5:1.5:6:6,eq=contrast=1.06:saturation=1.12:gamma=1.02,unsharp=5:5:0.7:5:5:0"
# Voz tras quitar el ruido: fuera graves de fondo, menos «caja», más presencia y compresión suave.
MEJORA_VOZ = ("highpass=f=80,equalizer=f=300:t=q:w=1:g=-2,equalizer=f=3200:t=q:w=1.5:g=1.5,"
              "acompressor=threshold=-20dB:ratio=3:attack=5:release=120:makeup=2")
# Cuánto ruido quita la IA (dB). Más alto = más limpio pero voz más metálica.
DF_LIMITE = 20
AUDIO_MEJOR = f"audio_mejor_a{DF_LIMITE}.m4a"  # el nombre cambia con el nivel: así no se reutiliza una caché vieja


def _deep_filter() -> Path:
    exe = ROOT / "tools" / "deep-filter.exe"
    if not exe.exists():
        import urllib.request
        exe.parent.mkdir(exist_ok=True)
        tmp = exe.with_suffix(".part")
        urllib.request.urlretrieve(DF_URL, tmp)
        tmp.replace(exe)
    return exe


def audio_mejorado(pid: str) -> Path:
    """Voz limpia con DeepFilterNet (IA local) + ecualización. Se guarda en caché como AUDIO_MEJOR."""
    d = _pdir(pid)
    salida = d / AUDIO_MEJOR
    if salida.exists() and salida.stat().st_mtime >= (d / "audio.m4a").stat().st_mtime:
        return salida
    tmp = d / "df_tmp"
    tmp.mkdir(exist_ok=True)
    try:
        _run(["-i", str(d / "audio.m4a"), "-ac", "1", "-ar", "48000", str(tmp / "voz.wav")])
        r = subprocess.run([str(_deep_filter()), "-D", "-a", str(DF_LIMITE), "-o", str(tmp / "out"), str(tmp / "voz.wav")],
                           capture_output=True, text=True)
        if r.returncode != 0 or not (tmp / "out" / "voz.wav").exists():
            raise RuntimeError("No se pudo limpiar la voz: " + (r.stderr.strip()[-500:] or "DeepFilterNet falló"))
        _run(["-i", str(tmp / "out" / "voz.wav"), "-af", MEJORA_VOZ, "-c:a", "aac", "-b:a", "192k", str(salida)])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return salida


# ---------- exportación ----------

def _mascara_circulo(path: Path, D: int, borde: int):
    m = Image.new("L", (D, D), 0)
    ImageDraw.Draw(m).ellipse([0, 0, D - 1, D - 1], fill=255)
    m.save(path / "mask.png")
    r = Image.new("RGBA", (D + 2 * borde, D + 2 * borde), (0, 0, 0, 0))
    ImageDraw.Draw(r).ellipse([0, 0, D + 2 * borde - 1, D + 2 * borde - 1], fill=(255, 255, 255, 235))
    r.save(path / "ring.png")


# ---------- gráficos con Remotion (marca) ----------

RES_VERTICAL = {"1080": (1080, 1920), "4k": (2160, 3840)}
REMOTION = ROOT / "remotion"
RENDERS = ROOT / "data" / "renders"
BRAND_FILE = ROOT / "brand.json"
BRAND_DEF = {"brand": "Michel AI Solutions", "eyebrow": "Michel AI Solutions", "cta": "¿Hablamos de tu proyecto?",
             "url": "", "lower_third_title": "", "lower_third_subtitle": "Michel AI Solutions"}


def brand() -> dict:
    try:
        return {**BRAND_DEF, **json.loads(BRAND_FILE.read_text(encoding="utf-8"))}
    except (FileNotFoundError, json.JSONDecodeError):
        return dict(BRAND_DEF)


def _ruta_render(comp: str, props: dict, transparente: bool) -> Path:
    clave = hashlib.sha1(json.dumps([comp, props, transparente], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    return RENDERS / f"{comp}-{clave}.{'mov' if transparente else 'mp4'}"


def render_lote(trabajos: list) -> list:
    """Renderiza [(comp, props, transparente)] con Remotion en local, empaquetando una sola vez. Caché por contenido."""
    RENDERS.mkdir(parents=True, exist_ok=True)
    rutas = [_ruta_render(*t) for t in trabajos]
    faltan, vistos = [], set()
    for (comp, props, transp), out in zip(trabajos, rutas):
        if not (out.exists() and out.stat().st_size > 0) and out not in vistos:
            vistos.add(out)
            faltan.append({"comp": comp, "props": props, "transparent": transp, "out": str(out)})
    if faltan:
        jf = RENDERS / f"lote-{uuid.uuid4().hex[:8]}.json"
        jf.write_text(json.dumps(faltan, ensure_ascii=False), encoding="utf-8")
        try:
            r = subprocess.run([shutil.which("node") or "node", "lote.mjs", str(jf)], cwd=REMOTION,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        finally:
            jf.unlink(missing_ok=True)
        if r.returncode != 0 or not all(Path(t["out"]).exists() for t in faltan):
            raise RuntimeError("Remotion falló: " + ((r.stderr or "") + (r.stdout or "")).strip()[-800:])
    return rutas


def render_remotion(comp: str, props: dict, transparente: bool) -> Path:
    return render_lote([(comp, props, transparente)])[0]


def add_overlay(pid: str, tipo: str, start: float, seconds: float, props: dict) -> dict:
    p = load(pid)
    o = {"id": uuid.uuid4().hex[:6], "type": tipo, "start": round(max(0.0, float(start)), 3),
         "seconds": round(min(15.0, max(1.5, float(seconds))), 2), "props": props}
    update(pid, overlays=sorted(p.get("overlays", []) + [o], key=lambda x: x["start"]))
    return o


def remove_overlay(pid: str, oid: str) -> dict:
    p = load(pid)
    return update(pid, overlays=[o for o in p.get("overlays", []) if o["id"] != oid])


def prepare_graphics(p: dict, keep: list, W: int, H: int, con_intro: bool, con_outro: bool, aviso=None) -> dict:
    """Intro, cierre, rótulos e iconos renderizados (todo en un solo lote de Remotion)."""
    b = brand()
    total = sum(y - x for x, y in keep)
    base = lambda s: {"w": W, "h": H, "seconds": float(s)}
    trabajos, cuando = [], []  # cuando: ("intro"/"outro", segundos) o ("overlay", t editado)
    if con_intro and p.get("intro"):
        i = p["intro"]
        trabajos.append(("Intro", {**base(i.get("seconds", 3)), "eyebrow": b["eyebrow"], "title": i.get("title", ""),
                                   "subtitle": i.get("subtitle", "")}, False))
        cuando.append(("intro", float(i.get("seconds", 3))))
    lado = 0
    for o in p.get("overlays", []):
        t = _remap_borde(o["start"], keep)
        if t >= total - 0.5:
            continue
        if o["type"] == "icon":
            pos = o["props"].get("position", "auto")
            if pos == "auto":
                pos = "top" if H > W else ("left", "right")[lado % 2]
                lado += 1
            trabajos.append(("IconPop", {**base(o["seconds"]), "icon": o["props"]["icon"], "label": o["props"].get("label", ""),
                                         "position": pos}, True))
        else:
            comp = "LowerThird" if o["type"] == "lower_third" else "Callout"
            trabajos.append((comp, {**base(o["seconds"]), **o["props"]}, True))
        cuando.append(("overlay", t, o["type"]))
    if con_outro and p.get("outro"):
        o = p["outro"]
        trabajos.append(("Outro", {**base(o.get("seconds", 4)), "brand": b["brand"],
                                   "cta": o.get("cta") if o.get("cta") is not None else b["cta"],
                                   "url": o.get("url") if o.get("url") is not None else b["url"]}, False))
        cuando.append(("outro", float(o.get("seconds", 4))))
    g = {"intro": None, "outro": None, "overlays": [], "pops": []}
    if not trabajos:
        return g
    aviso and aviso(f"Renderizando {len(trabajos)} gráfico{'s' if len(trabajos) > 1 else ''}…")
    for ruta, c in zip(render_lote(trabajos), cuando):
        if c[0] == "overlay":
            g["overlays"].append((ruta, c[1]))
            if c[2] == "icon":
                g["pops"].append(c[1])
        else:
            g[c[0]] = (ruta, c[1])
    return g


# ---------- efectos estilo redes (fase 4B) ----------

MUSICA = ROOT / "musica"
SFX = ROOT / "data" / "sfx"
EFECTOS_DEF = {"punch": False, "sfx": False, "music": "", "music_vol": 0.5}
# (patrón, icono, etiqueta). «automatiz*» = palabra que empieza así; «pagina* web» = frase. Sin tildes.
ICONOS = [
    ("gmail", "si:gmail", "Gmail"), ("google drive", "si:googledrive", "Google Drive"), ("drive", "si:googledrive", "Google Drive"),
    ("notion", "si:notion", "Notion"), ("calendar", "si:googlecalendar", "Calendar"), ("whatsapp", "si:whatsapp", "WhatsApp"),
    ("instagram", "si:instagram", "Instagram"), ("tiktok", "si:tiktok", "TikTok"), ("youtube", "si:youtube", "YouTube"),
    ("facebook", "si:facebook", "Facebook"), ("telegram", "si:telegram", "Telegram"), ("google", "si:google", "Google"),
    ("claude", "si:claude", "Claude"), ("stripe", "si:stripe", "Stripe"), ("shopify", "si:shopify", "Shopify"),
    ("wordpress", "si:wordpress", "WordPress"), ("n8n", "si:n8n", "n8n"), ("zapier", "si:zapier", "Zapier"),
    ("excel", "lucide:FileSpreadsheet", "Excel"), ("hoja* de calculo", "lucide:FileSpreadsheet", "Hojas de cálculo"),
    ("chatgpt", "lucide:MessageCircle", "ChatGPT"),
    ("pagina* web", "lucide:Globe", "Página web"), ("web", "lucide:Globe", "Web"), ("webs", "lucide:Globe", "Web"),
    ("automatiz*", "lucide:Workflow", "Automatización"), ("agente*", "lucide:Bot", "Agentes de IA"),
    ("inteligencia artificial", "lucide:Sparkles", "Inteligencia artificial"), ("ia", "lucide:Sparkles", "IA"),
    ("email*", "lucide:Mail", "Email"), ("correo*", "lucide:Mail", "Email"), ("cliente*", "lucide:Users", "Clientes"),
    ("empresa*", "lucide:Building2", "Empresas"), ("negocio*", "lucide:Building2", "Negocio"), ("pyme*", "lucide:Store", "Pymes"),
    ("dinero", "lucide:Euro", "Dinero"), ("euros", "lucide:Euro", "Euros"), ("precio*", "lucide:Euro", "Precio"),
    ("tiempo", "lucide:Clock", "Tiempo"), ("horas", "lucide:Clock", "Horas"), ("venta*", "lucide:TrendingUp", "Ventas"),
    ("crec*", "lucide:TrendingUp", "Crecimiento"), ("marketing", "lucide:Megaphone", "Marketing"), ("lead*", "lucide:Magnet", "Leads"),
    ("embudo*", "lucide:Funnel", "Embudo"), ("presupuesto*", "lucide:Receipt", "Presupuestos"), ("factura*", "lucide:Receipt", "Facturas"),
    ("problema*", "lucide:TriangleAlert", "Problema"), ("solucion*", "lucide:Lightbulb", "Solución"), ("idea*", "lucide:Lightbulb", "Idea"),
    ("dato*", "lucide:Database", "Datos"), ("segur*", "lucide:ShieldCheck", "Seguridad"), ("movil*", "lucide:Smartphone", "Móvil"),
    ("llamada*", "lucide:Phone", "Llamadas"), ("redes sociales", "lucide:Share2", "Redes sociales"), ("tarea*", "lucide:ListChecks", "Tareas"),
    ("reunion*", "lucide:CalendarDays", "Reuniones"), ("cita*", "lucide:CalendarDays", "Citas"), ("logistic*", "lucide:Truck", "Logística"),
    ("video*", "lucide:Video", "Vídeo"), ("pago*", "lucide:CreditCard", "Pagos"), ("objetivo*", "lucide:Target", "Objetivo"),
    ("rapid*", "lucide:Zap", "Rápido"), ("razona*", "lucide:Brain", "Razonan"), ("disparador*", "lucide:Zap", "Disparador"),
    ("profesional*", "lucide:Star", "Profesional"), ("consult*", "lucide:Handshake", "Consultoría"), ("busca*", "lucide:Search", "Búsqueda"),
]


def _plano(w: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", _norm(w)) if unicodedata.category(c) != "Mn")


def catalogo_iconos() -> list:
    vistos, out = set(), []
    for _, icono, etiqueta in ICONOS:
        if (icono, etiqueta) not in vistos:
            vistos.add((icono, etiqueta))
            out.append({"icon": icono, "label": etiqueta})
    return sorted(out, key=lambda x: x["label"].lower())


def pistas_musica() -> list:
    MUSICA.mkdir(exist_ok=True)
    return sorted(f.name for f in MUSICA.iterdir() if f.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"))


def detectar_iconos(p: dict, words: list, hueco: float = 3.2, repetir: float = 25.0) -> list:
    """Busca en lo que se dice palabras con icono. Devuelve [(t original, icono, etiqueta)] bien espaciados."""
    borrar = set(p["deleted"])
    vivos = [w for w in words if w["i"] not in borrar]
    planos = [_plano(w["w"]) for w in vivos]
    res, ultimo, usados = [], -99.0, {}
    for k, w in enumerate(vivos):
        if w["s"] - ultimo < hueco:
            continue
        for patron, icono, etiqueta in ICONOS:
            partes = patron.split()
            if k + len(partes) > len(planos):
                continue
            ok = all(planos[k + j].startswith(x[:-1]) if x.endswith("*") else planos[k + j] == x
                     for j, x in enumerate(partes))
            if ok and w["s"] - usados.get(icono, -99) >= repetir:
                res.append((w["s"], icono, etiqueta))
                ultimo = usados[icono] = w["s"]
                break
    return res


def auto_efectos(pid: str) -> dict:
    """Botón «Generar efectos»: iconos en las palabras clave, zoom de cara, sonidos y la primera música si hay."""
    p = load(pid)
    words = transcript(pid)["words"]
    manuales = [o for o in p.get("overlays", []) if not (o["type"] == "icon" and o["props"].get("auto"))]
    iconos = [{"id": uuid.uuid4().hex[:6], "type": "icon", "start": round(max(0.0, t - 0.15), 3), "seconds": 1.8,
               "props": {"icon": icono, "label": etiqueta, "position": "auto", "auto": True}}
              for t, icono, etiqueta in detectar_iconos(p, words)]
    ef = {**EFECTOS_DEF, **(p.get("effects") or {}), "punch": bool(p["has_camera"]), "sfx": True}
    pistas = pistas_musica()
    if not ef["music"] and pistas:
        ef["music"] = pistas[0]
    return update(pid, overlays=sorted(manuales + iconos, key=lambda x: x["start"]), effects=ef)


def calcular_punch(p: dict, words: list, keep: list) -> list:
    """Zoom de cara a saltos (estilo redes): cambia de plano en cada frase y en cada corte. Tiempo editado."""
    total = sum(b - a for a, b in keep)
    marcas, acc = {0.0}, 0.0
    for a, b in keep[:-1]:
        acc += b - a
        marcas.add(round(acc, 3))
    for bl in _bloques(p, words, keep, 70):
        marcas.add(round(bl[0]["s"], 3))
    limpias = []
    for m in sorted(marcas):
        if m < total - 1.0 and (not limpias or m - limpias[-1] >= 2.2):
            limpias.append(m)
    niveles = (1.0, 1.15, 1.0, 1.28)
    out = []
    for k, a in enumerate(limpias):
        b = limpias[k + 1] if k + 1 < len(limpias) else total
        if niveles[k % 4] > 1:
            out.append((a, b, niveles[k % 4]))
    return out


def punch_filter(punches: list, w: int, h: int) -> str:
    z = ("1+" + "+".join(f"{s - 1:.3f}*between(it,{a:.3f},{b - 0.001:.3f})" for a, b, s in punches)) if punches else "1"
    return (f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='clip(ih*0.42-ih/zoom/2,0,ih-ih/zoom)':"
            f"d=1:s={w}x{h}:fps={FPS}")


def sonidos() -> dict:
    """Pop y whoosh generados con ffmpeg (sin descargar nada)."""
    SFX.mkdir(parents=True, exist_ok=True)
    defs = {"pop": "aevalsrc='0.55*sin(2*PI*(500+1800*t)*t)*exp(-t*28)':d=0.22:s=48000",
            "whoosh": "anoisesrc=d=0.5:c=pink:a=0.6:r=48000,bandpass=f=1800:w=1600,"
                      "afade=t=in:d=0.3:curve=exp,afade=t=out:st=0.3:d=0.2,volume=0.7"}
    out = {}
    for k, src in defs.items():
        f = SFX / f"{k}.wav"
        if not f.exists():
            _run(["-f", "lavfi", "-i", src, "-ac", "2", str(f)])
        out[k] = f
    return out


# ---------- exportación ----------

def build_export_cmd(p: dict, keep: list, W: int, H: int, salida: Path, zooms: list = (), subtitulos: bool = False,
                     graficos: dict | None = None, punches: list = (), audio_fx: dict | None = None) -> list:
    """audio_fx: {"music": ruta|None, "music_vol": 0-1, "sfx": [(t editado, ruta wav)]}"""
    d = _pdir(p["id"])
    g = graficos or {"intro": None, "outro": None, "overlays": []}
    vertical = H > W
    layout = p["layout"]
    if layout in ("bubble", "split") and not (p["has_screen"] and p["has_camera"]):
        layout = "screen" if p["has_screen"] else "camera"
    if layout == "screen" and not p["has_screen"]:
        layout = "camera"
    if layout == "camera" and not p["has_camera"]:
        layout = "screen"
    if vertical and layout in ("bubble", "split"):
        layout = "stack"
    expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in keep)
    sel_v = f"select='{expr}',setpts=N/{FPS}/TB"
    mejora = p.get("enhance", True)
    sel_c = sel_v + (f",{MEJORA_CAMARA}" if mejora else "")  # la cámara, además, con color y nitidez
    if punches and p["has_camera"]:
        sel_c += "," + punch_filter(punches, *tamano(d / "camera.mp4"))  # zoom de cara a saltos
    fondo = "0x0f1115"
    entradas, f = [], []
    n = 0

    def entrada(*args):
        nonlocal n
        entradas.extend(args)
        n += 1
        return n - 1

    if layout != "camera":
        i_s = entrada("-i", str(d / "screen.mp4"))
    if layout in ("camera", "bubble", "split", "stack"):
        i_c = entrada("-i", str(d / "camera.mp4"))
    i_a = entrada("-i", str(d / (AUDIO_MEJOR if mejora and (d / AUDIO_MEJOR).exists() else "audio.m4a")))
    scr = (f"[{i_s}:v]{sel_v}" + (f",{zoom_filter(zooms, d / 'screen.mp4')}" if zooms else "")) if layout != "camera" else ""
    ajusta = lambda w, h: f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={fondo},setsar=1"
    cubre = lambda w, h: f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"

    if layout == "screen" and vertical:
        f.append(f"{scr},split[sa][sb];[sa]{cubre(W, H)},boxblur=30:3[sbg];"
                 f"[sb]scale={W}:{H}:force_original_aspect_ratio=decrease[sfg];[sbg][sfg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]")
    elif layout == "screen":
        f.append(f"{scr},{ajusta(W, H)}[v]")
    elif layout == "camera" and not vertical and (lambda wh: wh[1] > wh[0])(tamano(d / "camera.mp4")):
        # Vídeo de móvil en vertical dentro de un 16:9: entero, sobre un fondo desenfocado de sí mismo.
        f.append(f"[{i_c}:v]{sel_c},split[ca][cb];[ca]{cubre(W, H)},boxblur=30:3[cbg];"
                 f"[cb]scale={W}:{H}:force_original_aspect_ratio=decrease[cfg];[cbg][cfg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]")
    elif layout == "camera":
        f.append(f"[{i_c}:v]{sel_c},{cubre(W, H)}[v]")
    elif layout == "stack":  # vertical: cámara arriba, pantalla abajo
        hc = int(H * 0.42) // 2 * 2
        f.append(f"[{i_c}:v]{sel_c},{cubre(W, hc)}[c]")
        f.append(f"{scr},{ajusta(W, H - hc)}[s]")
        f.append("[c][s]vstack=inputs=2[v]")
    elif layout == "split":
        cw = int(W * 0.32) // 2 * 2
        f.append(f"{scr},{ajusta(W - cw, H)}[s]")
        f.append(f"[{i_c}:v]{sel_c},{cubre(cw, H)}[c]")
        f.append("[s][c]hstack=inputs=2[v]")
    else:  # bubble
        size = float(p.get("bubble", {}).get("size", 0.28))
        D = int(H * size) // 2 * 2
        borde = max(2, H // 270)
        _mascara_circulo(d, D, borde)
        i_m = entrada("-loop", "1", "-framerate", str(FPS), "-i", str(d / "mask.png"))
        i_r = entrada("-loop", "1", "-framerate", str(FPS), "-i", str(d / "ring.png"))
        margen = int(H * 0.04)
        esquina = p.get("bubble", {}).get("corner", "bl")
        x = margen if esquina in ("bl", "tl") else W - D - margen
        y = margen if esquina in ("tl", "tr") else H - D - margen
        f.append(f"{scr},{ajusta(W, H)}[s]")
        f.append(f"[{i_c}:v]{sel_c},crop='min(iw,ih)':'min(iw,ih)',scale={D}:{D},format=rgba[c]")
        f.append(f"[{i_m}:v]format=gray,scale={D}:{D}[m]")
        f.append("[c][m]alphamerge[b]")
        f.append(f"[s][{i_r}:v]overlay={x - borde}:{y - borde}:shortest=1[s2]")
        f.append(f"[s2][b]overlay={x}:{y}:shortest=1[v]")

    actual = "v"
    for k, (ruta, t) in enumerate(g["overlays"]):  # rótulos transparentes de Remotion
        idx = entrada("-i", str(ruta))
        f.append(f"[{idx}:v]setpts=PTS-STARTPTS+{t:.3f}/TB[g{k}]")
        f.append(f"[{actual}][g{k}]overlay=0:0:eof_action=pass:format=auto[o{k}]")
        actual = f"o{k}"
    if subtitulos:
        f.append(f"[{actual}]subtitles=captions.ass[vsub]")
        actual = "vsub"
    fx = audio_fx or {}
    mezcla = bool(fx.get("music") or fx.get("sfx"))
    estereo = "aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo"
    f.append(f"[{i_a}:a]aselect='{expr}',asetpts=N/SR/TB,loudnorm=I=-16:TP=-1.5:LRA=11,"
             f"{estereo}[{'voz' if mezcla else 'a'}]")
    if mezcla:
        dur = sum(b - a for a, b in keep)
        pistas = ["[vz]"]
        f.append("[voz]asplit=2[vz][llave]" if fx.get("music") else "[voz]anull[vz]")
        if fx.get("music"):  # música en bucle que baja sola cuando hablas (ducking)
            im = entrada("-stream_loop", "-1", "-i", str(fx["music"]))
            vol = 0.06 + 0.3 * min(1.0, max(0.0, float(fx.get("music_vol", 0.5))))
            f.append(f"[{im}:a]{estereo},atrim=0:{dur:.3f},asetpts=N/SR/TB,volume={vol:.3f},afade=t=in:d=1,"
                     f"afade=t=out:st={max(0.0, dur - 2.5):.3f}:d=2.5[mus]")
            f.append("[mus][llave]sidechaincompress=threshold=0.015:ratio=6:attack=30:release=500[mduck]")
            pistas.append("[mduck]")
        for k, (t, ruta) in enumerate(fx.get("sfx") or []):
            ix = entrada("-i", str(ruta))
            ms = int(max(0.0, t) * 1000)
            f.append(f"[{ix}:a]{estereo},adelay={ms}:all=1[sx{k}]")
            pistas.append(f"[sx{k}]")
        f.append("".join(pistas) + f"amix=inputs={len(pistas)}:duration=first:normalize=0,alimiter=limit=0.95:level=false[a]")

    partes = []
    for clave in ("intro", None, "outro"):
        if clave is None:
            f.append(f"[{actual}]fps={FPS},format=yuv420p,setsar=1[mv]")
            partes.append(("[mv]", "[a]"))
            continue
        if not g[clave]:
            continue
        ruta, secs = g[clave]
        iv = entrada("-i", str(ruta))
        ia = entrada("-f", "lavfi", "-t", f"{secs:.3f}", "-i", "anullsrc=r=48000:cl=stereo")
        f.append(f"[{iv}:v]fps={FPS},scale={W}:{H},format=yuv420p,setsar=1[{clave}v]")
        partes.append((f"[{clave}v]", f"[{ia}:a]"))
    if len(partes) > 1:
        f.append("".join(v + a for v, a in partes) + f"concat=n={len(partes)}:v=1:a=1[vf][af]")
        vmap, amap = "[vf]", "[af]"
    else:
        vmap, amap = "[mv]", "[a]"
    total = sum(b - a for a, b in keep) + sum(g[k][1] for k in ("intro", "outro") if g[k])
    preset = "fast" if max(W, H) > 2000 else "medium"
    return [FF, "-hide_banner", "-loglevel", "error", "-y", *entradas, "-filter_complex", ";".join(f),
            "-map", vmap, "-map", amap, "-t", f"{total:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", preset,
            "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats", str(salida)]


def export(pid: str, res: str = "1080", short: dict | None = None):
    """Exporta el vídeo completo (16:9) o, con short={'start','end','outro','captions'}, un Short vertical 9:16."""
    tipo = "short" if short else "video"
    estado = lambda **k: update(pid, export={"status": "running", "progress": 0, "res": res, "kind": tipo, "file": None,
                                             "srt": None, "error": None, **k})
    try:
        p = load(pid)
        words = transcript(pid)["words"]
        keep = keep_ranges(p, words)
        d = _pdir(pid)
        base_nombre = re.sub(r"[^A-Za-z0-9_-]+", "-", p["title"]).strip("-")[:40] or "video"
        if short:
            a, b = float(short["start"]), float(short["end"])
            keep = [[max(x, a), min(y, b)] for x, y in keep if min(y, b) - max(x, a) > 0.05]
            W, H = RES_VERTICAL[res]
            nombre = f"{base_nombre}-short-{int(a)}s-{res}"
        else:
            W, H = RESOLUCIONES[res]
            nombre = f"{base_nombre}-{res}"
        if not keep:
            raise RuntimeError("No queda nada que exportar en ese tramo")
        salida = d / f"{nombre}.mp4"
        estado(message="Preparando…")
        if p.get("enhance", True):
            estado(message="Limpiando la voz con IA…")
            audio_mejorado(pid)
        g = prepare_graphics(p, keep, W, H, con_intro=not short, con_outro=bool(short.get("outro")) if short else True,
                             aviso=lambda m: estado(message=m))
        zooms = map_zooms(p.get("zooms", []), keep)
        ef = {**EFECTOS_DEF, **(p.get("effects") or {})}
        punches = calcular_punch(p, words, keep) if ef["punch"] else []
        audio_fx = {"music": None, "music_vol": ef["music_vol"], "sfx": []}
        if ef["music"] and (MUSICA / ef["music"]).exists():
            audio_fx["music"] = MUSICA / ef["music"]
        if ef["sfx"]:
            snd = sonidos()
            audio_fx["sfx"] = [(t, snd["pop"]) for t in g["pops"]]
            audio_fx["sfx"] += [(a, snd["whoosh"]) for a, _, s in punches if s > 1.2 and a > 0.5]
        cap = dict(p.get("captions") or {})
        if short and short.get("captions", True):
            cap = {"enabled": True, "style": "bold"}
        if cap.get("enabled"):
            (d / "captions.ass").write_text(ass(p, words, keep, W, H, cap.get("style", "clean")), encoding="utf-8")
        total = sum(y - x for x, y in keep) + sum(g[k][1] for k in ("intro", "outro") if g[k])
        estado(message="Exportando…")
        log = d / "export.log"
        flog = open(log, "w", encoding="utf-8")
        proc = subprocess.Popen(build_export_cmd(p, keep, W, H, salida, zooms, bool(cap.get("enabled")), g, punches, audio_fx),
                                stdout=subprocess.PIPE, stderr=flog, text=True, cwd=d)
        ultimo = 0
        for linea in proc.stdout:
            if linea.startswith("out_time_us="):
                try:
                    prog = min(99, int(int(linea.split("=")[1]) / 1e6 / total * 100))
                except ValueError:
                    continue
                if prog >= ultimo + 2:
                    ultimo = prog
                    estado(progress=prog, message="Exportando…")
        codigo = proc.wait()
        flog.close()
        if codigo != 0:
            raise RuntimeError(log.read_text(encoding="utf-8", errors="replace").strip()[-1200:] or "ffmpeg falló")
        offset = g["intro"][1] if g["intro"] else 0.0
        (d / f"{nombre}.srt").write_text(srt(p, words, keep, offset), encoding="utf-8")
        update(pid, export={"status": "done", "progress": 100, "res": res, "kind": tipo, "file": f"{nombre}.mp4",
                            "srt": f"{nombre}.srt", "error": None, "duration": round(total, 2), "message": ""})
    except Exception as e:
        update(pid, export={"status": "error", "progress": 0, "res": res, "kind": tipo, "file": None, "srt": None,
                            "error": str(e)})
