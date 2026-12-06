"""Abre un túnel de Cloudflare hacia LocalTella y da el enlace para usarlo desde el móvil (web en Vercel)."""
import re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import core

WEB = "https://localtella-vercel.vercel.app"
EXE = shutil.which("cloudflared") or r"C:\Program Files (x86)\cloudflared\cloudflared.exe"

try:
    p = subprocess.Popen([EXE, "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:5190"],
                         stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
except OSError as e:
    sys.exit(f"No se pudo abrir cloudflared: {e}")
for linea in p.stderr:
    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", linea)
    if m:
        enlace = f"{WEB}/?pc={m.group(0)}&k={core.clave()}"
        try:
            subprocess.run("clip", input=enlace.encode("utf-16-le"), check=False)
        except OSError:
            pass
        print("\nListo. Abre este enlace en el móvil (ya está copiado; pásatelo por WhatsApp o correo):\n")
        print("  " + enlace + "\n")
        print("Deja esta ventana abierta mientras lo uses. Cada vez que la abras el enlace cambia.\n", flush=True)
        break
for _ in p.stderr:  # seguir leyendo para que cloudflared no se bloquee
    pass
sys.exit(p.wait())
