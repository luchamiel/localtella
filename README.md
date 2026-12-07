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
- **Guion**: si lees un texto, pégalo al grabar, al importar o después en el editor («Pegar o cambiar guion…»).
  Whisper lo recibe como contexto y luego cada palabra se corrige contra el guion (nombres, marcas, términos de
  obra), sin tocar los tiempos ni las muletillas. Lo que digas fuera del guion se queda como lo dijiste.
- **Editar por texto**: tacha palabras (selección + Supr o doble clic) y se cortan del vídeo. **Limpiar**
  quita muletillas (eh, em, o sea…) y silencios largos detectados con auto-editor, sin cortar nunca voz.
- **Diseños**: solo pantalla, solo cámara, pantalla con burbuja de cámara (esquina y tamaño) o pantalla
  dividida.
- **Extras**: mejora de audio e imagen (voz limpia con IA local DeepFilterNet), subtítulos quemados (clásicos o
  grandes, con la palabra que se dice iluminada) y zoom automático en cada clic.
- **Efectos estilo redes** (botón «Generar efectos» o herramienta MCP `effects`): iconos que saltan cuando dices
  palabras clave (web, automatización, Excel, Gmail…), zoom de cara a saltos en cada frase, sonidos pop/whoosh y
  música de fondo que baja sola cuando hablas. La música va en la carpeta `musica/` (p. ej. de pixabay.com/music).
  Todo se revisa en la lista de rótulos antes de exportar; los iconos se editan en `ICONOS` de `app/core.py`.
- **Rótulos de marca** (Remotion, plantillas Michel AI Solutions en `remotion/src/Templates.tsx`): intro,
  rótulo (lower third), destacado y cierre con tu web. Se renderizan en local y se guardan en caché.
- **Exportar**: MP4 1080p o 4K y subtítulos SRT ajustados a los cortes, o un **Short vertical 9:16** de un tramo
  (cámara arriba y pantalla abajo, subtítulos grandes).

Para tocar las plantillas: `cd remotion && npx remotion studio`. Los datos de marca (nombre, web, llamada a la
acción) están en `brand.json` o en la herramienta MCP `set_brand`.

## Usar desde el móvil

1. En el PC, con LocalTella arrancado, abre `remoto.cmd`. Instala cloudflared la primera vez, abre un túnel hacia
   este PC y copia un enlace del tipo `https://localtella-vercel.vercel.app/?pc=…&k=…`.
2. Pásate ese enlace al móvil (WhatsApp, correo) y ábrelo. La web de Vercel solo es la puerta de entrada:
   recuerda la dirección de tu PC y te lleva a ella. Los vídeos van del móvil a tu PC por el túnel de Cloudflare
   (cifrado) y no se guardan en Vercel ni en Cloudflare.
3. Desde ahí puedes importar vídeos de la galería, grabar con la cámara, editar y descargar.

El PC tiene que estar encendido con LocalTella y `remoto.cmd` abiertos. Cada vez que abres `remoto.cmd` el enlace
cambia, así que vuelve a pasártelo. Desde fuera del PC hace falta la clave de `data/clave.txt` (va dentro del
enlace); si la borras se crea otra y los enlaces viejos dejan de valer. Los archivos grandes se suben en trozos
de 50 MB. Desde el navegador del móvil no se puede grabar la pantalla.

## Datos

Cada grabación vive en `data/projects/<id>/`: pistas originales (`*.webm` grabadas, `*.in` importadas), pistas normalizadas
(`screen.mp4`, `camera.mp4`, `audio.m4a`), `transcript.json`, `events.json`, `project.json` y las
exportaciones.

## Editar desde Claude Code (MCP)

Ya registrado a nivel de usuario. Si hiciera falta repetirlo:

```
claude mcp add --scope user localtella -- C:\Users\Luca\Projects\localtella\.venv\Scripts\python.exe C:\Users\Luca\Projects\localtella\app\mcp_server.py
```

Herramientas: `import_video`, `set_script`, `list_projects`, `get_project`, `get_transcript`, `get_words`, `remove_fillers`, `cut_ranges`,
`set_layout`, `add_captions`, `auto_zoom`, `export`, `set_intro`, `set_outro`, `add_lower_third`, `add_callout`,
`remove_overlay`, `export_short`, `set_brand`. Trabajan sobre los mismos archivos que la web (no hace
falta que esté abierta) y la web se actualiza sola al volver a la pestaña. Ejemplo: «En mi última grabación
quita las muletillas, corta la parte donde hablo del precio, pon la burbuja abajo a la derecha, subtítulos
grandes y zoom en los clics, y expórtalo en 4K». O bien: «Importa `C:\Users\yo\Videos\obra.mp4`, límpialo y
sácame un Short del mejor trozo».
