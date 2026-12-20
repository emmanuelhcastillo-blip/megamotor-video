# Megamotor Web
El motor de edición en el navegador (sin servidor): ffmpeg.wasm + Whisper (transformers.js). El video nunca sale del celular.
- `js/motor.js`: la línea de tiempo (port de `engine/megamotor/linea`), compila un proyecto JSON a ffmpeg.
- `js/ia.js`: seguimiento de la persona, acercamientos, quitar pausas, ritmo y montaje.
- `js/app.js`: interfaz y transcripción.
- `vercel.json`: aislamiento (COOP/COEP) para usar el ffmpeg de varios núcleos.
Publicada en Vercel con raíz `web/`.
