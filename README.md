# LocalTella

Grabador y editor de vídeo con IA que funciona entero en este ordenador. Ningún vídeo sale a internet.

## Arrancar

Doble clic en `arrancar.cmd`, o desde una terminal:

```
arrancar.cmd
```

Se abre http://127.0.0.1:5190. La primera vez crea el entorno e instala las dependencias (unos minutos), y la
primera transcripción descarga el modelo de Whisper (~1,6 GB).

Necesita: Windows, `ffmpeg`, `uv` y Node.js en el PATH (`winget install Gyan.FFmpeg astral-sh.uv OpenJS.NodeJS.LTS`) y Chrome o Edge.
Usa la GPU NVIDIA si la hay (Whisper large-v3-turbo int8, ~2,5 GB de VRAM); si no, Whisper `small` en CPU.

## Qué hace

- **Grabar**: pantalla y cámara+micrófono en pistas separadas (dos MediaRecorder) y registro de clics y
  posición del ratón en toda la pantalla (`events.json`, tiempos ya alineados con el vídeo).
- **Importar**: botón «Importar vídeo» para traer un MP4, MOV o WEBM que ya tengas (del móvil, de la cámara o una
  grabación de pantalla con voz), opcionalmente con una grabación de pantalla aparte. Se copia, se transcribe y se
  edita igual que una grabación. Los vídeos verticales del móvil salen enteros en 16:9, sobre fondo desenfocado.
- **Transcribir**: faster-whisper con tiempos por palabra.
- **Editar por texto**: tacha palabras (selección + Supr o doble clic) y se cortan del vídeo. **Limpiar**
  quita muletillas (eh, em, o sea…) y silencios largos detectados con auto-editor, sin cortar nunca voz.
- **Diseños**: solo pantalla, solo cámara, pantalla con burbuja de cámara (esquina y tamaño) o pantalla
  dividida.
- **Extras**: subtítulos quemados (clásicos o grandes) y zoom automático en cada clic.
- **Rótulos de marca** (Remotion, plantillas Michel AI Solutions en `remotion/src/Templates.tsx`): intro,
  rótulo (lower third), destacado y cierre con tu web. Se renderizan en local y se guardan en caché.
- **Exportar**: MP4 1080p o 4K y subtítulos SRT ajustados a los cortes, o un **Short vertical 9:16** de un tramo
  (cámara arriba y pantalla abajo, subtítulos grandes).

Para tocar las plantillas: `cd remotion && npx remotion studio`. Los datos de marca (nombre, web, llamada a la
acción) están en `brand.json` o en la herramienta MCP `set_brand`.

## Usar desde el móvil

Con LocalTella arrancado en el PC, abre `movil.cmd`. Instala Tailscale si falta, te pide iniciar sesión y
publica LocalTella **solo dentro de tu red privada** con una dirección `https://<tu-pc>.<algo>.ts.net`. En el
móvil instala la app Tailscale con la misma cuenta y abre esa dirección: puedes importar vídeos de la galería,
grabar con la cámara del móvil, editar y descargar el resultado. El PC hace todo el trabajo y tiene que estar
encendido. Los vídeos no pasan por ningún servidor de terceros. Desde el navegador del móvil no se puede grabar
la pantalla.

## Datos

Cada grabación vive en `data/projects/<id>/`: pistas originales (`*.webm` grabadas, `*.in` importadas), pistas normalizadas
(`screen.mp4`, `camera.mp4`, `audio.m4a`), `transcript.json`, `events.json`, `project.json` y las
exportaciones.

## Editar desde Claude Code (MCP)

Ya registrado a nivel de usuario. Si hiciera falta repetirlo:

```
claude mcp add --scope user localtella -- C:\Users\Luca\Projects\localtella\.venv\Scripts\python.exe C:\Users\Luca\Projects\localtella\app\mcp_server.py
```

Herramientas: `import_video`, `list_projects`, `get_project`, `get_transcript`, `get_words`, `remove_fillers`, `cut_ranges`,
`set_layout`, `add_captions`, `auto_zoom`, `export`, `set_intro`, `set_outro`, `add_lower_third`, `add_callout`,
`remove_overlay`, `export_short`, `set_brand`. Trabajan sobre los mismos archivos que la web (no hace
falta que esté abierta) y la web se actualiza sola al volver a la pestaña. Ejemplo: «En mi última grabación
quita las muletillas, corta la parte donde hablo del precio, pon la burbuja abajo a la derecha, subtítulos
grandes y zoom en los clics, y expórtalo en 4K». O bien: «Importa `C:\Users\yo\Videos\obra.mp4`, límpialo y
sácame un Short del mejor trozo».
