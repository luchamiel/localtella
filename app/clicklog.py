"""Registro global de clics y posición del ratón mientras se graba (pynput, solo local)."""
import ctypes, json, os, threading, time
from pathlib import Path

_estado = {"listener": None, "t0": 0.0, "events": [], "last_move": 0.0, "dest": None}
_lock = threading.Lock()


def tamano_pantalla():
    if os.name == "nt":
        u = ctypes.windll.user32
        return {"w": u.GetSystemMetrics(0), "h": u.GetSystemMetrics(1)}
    return None


def start(dest: Path):
    from pynput import mouse
    stop()

    def t():
        return round(time.monotonic() - _estado["t0"], 3)

    def on_move(x, y):
        ahora = time.monotonic()
        if ahora - _estado["last_move"] >= 1 / 30:  # máximo 30 muestras por segundo
            _estado["last_move"] = ahora
            with _lock:
                _estado["events"].append({"t": t(), "type": "move", "x": x, "y": y})

    def on_click(x, y, button, pressed):
        if pressed:
            with _lock:
                _estado["events"].append({"t": t(), "type": "click", "x": x, "y": y, "button": button.name})

    def on_scroll(x, y, dx, dy):
        with _lock:
            _estado["events"].append({"t": t(), "type": "scroll", "x": x, "y": y, "dy": dy})

    _estado.update(t0=time.monotonic(), events=[], last_move=0.0, dest=dest)
    lst = mouse.Listener(on_move=on_move, on_click=on_click, on_scroll=on_scroll)
    lst.start()
    _estado["listener"] = lst


def stop():
    lst = _estado.get("listener")
    if lst is None:
        return 0
    lst.stop()
    _estado["listener"] = None
    with _lock:
        evs = list(_estado["events"])
    dest = _estado["dest"]
    if dest:
        dest.write_text(json.dumps({"screen": tamano_pantalla(), "events": evs}), encoding="utf-8")
    return len(evs)
