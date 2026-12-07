// Renderiza varios clips de Remotion empaquetando el proyecto una sola vez.
// Uso: node lote.mjs trabajos.json   ([{comp, props, out, transparent}])
import fs from "node:fs";
import path from "node:path";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

try {
  const trabajos = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
  const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts"), rspack: true });
  for (const t of trabajos) {
    const composition = await selectComposition({ serveUrl, id: t.comp, inputProps: t.props });
    const tmp = t.out + ".part" + path.extname(t.out);
    await renderMedia({
      composition, serveUrl, inputProps: t.props, outputLocation: tmp, logLevel: "error",
      ...(t.transparent
        ? { codec: "prores", proResProfile: "4444", pixelFormat: "yuva444p10le", imageFormat: "png" }
        : { codec: "h264", crf: 16, imageFormat: "jpeg" }),
    });
    fs.renameSync(tmp, t.out);
  }
} catch (e) {
  console.error(e && e.stack ? e.stack : String(e));
  process.exit(1);
}
