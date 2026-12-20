// Megamotor Web · interfaz. Todo corre en el navegador: tu video no sale de tu celular.
import { FFmpeg } from "../ffmpeg/ffmpeg/index.js";
import * as motor from "./motor.js";
import * as ia from "./ia.js";

const $ = s => document.querySelector(s);
const ff = new FFmpeg();
let listo = null, log = [], escuchar = null;
const meta = {};
const aviso = t => { const d = $("#detalles"); d.hidden = false; d.querySelector("pre").textContent += t + "\n"; };
async function metaDe(file) {   // duración y tamaño fiables desde el propio navegador
  const url = URL.createObjectURL(file);
  try {
    if (/^image\//.test(file.type)) { const b = await createImageBitmap(file); return { ancho: b.width, alto: b.height, dur: 0 }; }
    const el = document.createElement(/^audio\//.test(file.type) ? "audio" : "video"); el.preload = "metadata"; el.muted = true; el.src = url;
    await new Promise((ok, mal) => { el.onloadedmetadata = ok; el.onerror = mal; setTimeout(ok, 8000); });
    return { ancho: el.videoWidth || 0, alto: el.videoHeight || 0, dur: isFinite(el.duration) ? el.duration : 0 };
  } catch { return {}; } finally { URL.revokeObjectURL(url); }
}
const estado = (t, pct) => { $("#estado").textContent = t; if (pct != null) $("#barra").style.width = Math.max(2, Math.min(100, pct)) + "%"; };

async function cargarMotor() {
  if (listo) return listo;
  listo = (async () => {
    estado("Preparando el motor de edición…", 3);
    ff.on("log", ({ message }) => { log.push(message); if (log.length > 400) log.shift(); escuchar && escuchar(message); });
    const mt = self.crossOriginIsolated && navigator.hardwareConcurrency > 1, base = new URL(mt ? "../ffmpeg/core-mt/" : "../ffmpeg/core/", import.meta.url).href;
    await ff.load({ coreURL: base + "ffmpeg-core.js", wasmURL: base + "ffmpeg-core.wasm", ...(mt ? { workerURL: base + "ffmpeg-core.worker.js" } : {}) });
    for (const d of ["/fuentes", "/modelos", "/tmp", "/in"]) await ff.createDir(d).catch(() => {});
    const bajar = async (u) => new Uint8Array(await (await fetch(new URL(u, location.href))).arrayBuffer());
    await ff.writeFile("/fuentes/InterDisplay-Black.otf", await bajar("fuentes/InterDisplay-Black.otf"));
    await ff.writeFile("/modelos/voz-limpia.rnnn", await bajar("modelos/voz-limpia.rnnn"));
    $("#hilos").textContent = mt ? `Motor rápido (${navigator.hardwareConcurrency} núcleos)` : "Motor en modo simple (1 núcleo)";
  })();
  return listo;
}

// entorno que el motor necesita
const env = {
  async probar(nombre) {
    const ini = log.length; await ff.exec(["-hide_banner", "-i", nombre]).catch(() => {});
    const txt = log.slice(ini).join(""), d = /Duration:\s*(\d+):(\d+):([\d.]+)/.exec(txt), v = /Video:.*?(\d{2,5})x(\d{2,5})/.exec(txt), m = meta[nombre] || {};
    let ancho = v ? +v[1] : 0, alto = v ? +v[2] : 0;
    if (/rotate\s*:\s*-?90|rotation of -?90/.test(txt)) [ancho, alto] = [alto, ancho];
    return { dur: m.dur || (d ? +d[1] * 3600 + +d[2] * 60 + +d[3] : 5), ancho: m.ancho || ancho, alto: m.alto || alto, audio: /Audio:/.test(txt) };
  },
  async muestras(nombre, ini, dur) {
    const px = [];
    for (let i = 0; i < 5; i++) { const t = ini + dur * (i + 0.5) / 5;
      await ff.exec(["-v", "error", "-ss", t.toFixed(2), "-i", nombre, "-frames:v", "1", "-vf", "scale=160:90", "-f", "rawvideo", "-pix_fmt", "rgb24", "-y", "/tmp/m.raw"]);
      try { const b = await ff.readFile("/tmp/m.raw"); for (const x of b) px.push(x / 255); } catch {} }
    return px.length ? Float32Array.from(px) : null;
  },
  async leerTexto(u) { return (await fetch(new URL(u, location.href))).text(); },
};

async function pcm(nombre, sr, seg) {
  await ff.exec(["-v", "error", "-i", nombre, ...(seg ? ["-t", String(seg)] : []), "-ac", "1", "-ar", String(sr), "-f", "f32le", "-y", "/tmp/a.pcm"]);
  const b = await ff.readFile("/tmp/a.pcm"); return new Float32Array(b.buffer, b.byteOffset, b.byteLength / 4);
}

// transcripción con Whisper dentro del navegador (el modelo se baja una vez y queda guardado)
async function transcribir(nombre) {
  estado("Bajando el oído de la IA (solo la primera vez)…", 18);
  const { pipeline, env: tenv } = await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1");
  tenv.allowLocalModels = false;
  const audio = await pcm(nombre, 16000);
  const opciones = { language: "spanish", task: "transcribe", chunk_length_s: 30, stride_length_s: 5 };
  const prog = p => { if (p.status === "progress" && p.total) estado(`Bajando el oído de la IA… ${Math.round(p.loaded / p.total * 100)}%`, 18 + p.loaded / p.total * 10); };
  for (const modelo of ["onnx-community/whisper-base_timestamped", "Xenova/whisper-base"]) {
    try {
      const asr = await pipeline("automatic-speech-recognition", modelo, { dtype: "q8", progress_callback: prog });
      estado("Escuchando tu video…", 30);
      const r = await asr(audio, { ...opciones, return_timestamps: "word" });
      const ws = (r.chunks || []).map(c => ({ w: c.text.trim(), ini: c.timestamp[0], fin: c.timestamp[1] ?? c.timestamp[0] + 0.3 })).filter(w => w.w);
      if (ws.length) return ajustar(ws);
    } catch (e) { aviso(`Palabras con ${modelo}: ${e.message || e}`); }
  }
  // respaldo: frases con tiempo y palabras repartidas por largo
  const asr = await pipeline("automatic-speech-recognition", "Xenova/whisper-base", { dtype: "q8", progress_callback: prog });
  const r = await asr(audio, { ...opciones, return_timestamps: true }), ws = [];
  for (const c of r.chunks || []) { const [a, b] = c.timestamp, pal = c.text.trim().split(/\s+/).filter(Boolean), tot = pal.reduce((s, p) => s + p.length, 0) || 1; let t = a;
    for (const p of pal) { const d = ((b ?? a + 2) - a) * p.length / tot; ws.push({ w: p, ini: t, fin: t + d }); t += d; } }
  return ajustar(ws);
}
const ajustar = ws => ws.map(w => ({ ...w, fin: w.fin - w.ini > 0.9 ? w.ini + 0.6 : w.fin }));

async function render(P, nombreSalida, calidad) {
  const c = await motor.compilar(P, env);
  for (const [k, v] of Object.entries(c.archivos)) await ff.writeFile(k, new TextEncoder().encode(v));
  const { grafo, args } = motor.argumentos(c, "/tmp/" + nombreSalida, { escala: calidad === "alta" ? 1 : 2 / 3, preset: "ultrafast", crf: calidad === "alta" ? 20 : 22 });
  await ff.writeFile("/tmp/grafo.txt", new TextEncoder().encode(grafo));
  const t0 = performance.now();
  const onP = ({ time }) => { const s = time / 1e6; if (s > 0) estado(`Renderizando… ${Math.min(99, Math.round(s / c.total * 100))}% · ${Math.round((performance.now() - t0) / 1000)} s`, 45 + Math.min(54, s / c.total * 54)); };
  ff.on("progress", onP);
  const code = await ff.exec(["-y", "-v", "error", ...args]);
  ff.off("progress", onP);
  if (code !== 0) throw new Error("El render falló. Últimas líneas:\n" + log.slice(-12).join("\n"));
  const out = await ff.readFile("/tmp/" + nombreSalida);
  return { blob: new Blob([out.buffer], { type: "video/mp4" }), segundos: Math.round((performance.now() - t0) / 1000), total: c.total };
}

async function subir(file, nombre) { meta[nombre] = await metaDe(file); await ff.writeFile(nombre, new Uint8Array(await file.arrayBuffer())); return nombre; }

function mostrar(res, P, nombre) {
  const url = URL.createObjectURL(res.blob);
  $("#resultado").hidden = false; $("#video").src = url;
  $("#descargar").href = url; $("#descargar").download = nombre;
  $("#proyecto").href = URL.createObjectURL(new Blob([JSON.stringify(P, null, 1)], { type: "application/json" }));
  $("#info").textContent = `${res.total.toFixed(1)} s de video · renderizado en ${res.segundos} s · ${(res.blob.size / 1e6).toFixed(1)} MB`;
  estado("Listo. Revísalo y descárgalo.", 100); $("#resultado").scrollIntoView({ behavior: "smooth" });
}

function trabajando(si) { document.querySelectorAll("button.ir").forEach(b => b.disabled = si); $("#progreso").hidden = false; }
function fallo(e) { console.error(e); estado("Algo falló: " + (e.message || e), 100); $("#barra").classList.add("mal"); }

$("#ir-reel").onclick = async () => {
  const f = $("#video-in").files[0]; if (!f) return estado("Elige primero tu video.", 0), ($("#progreso").hidden = false);
  trabajando(true); $("#barra").classList.remove("mal");
  try {
    await cargarMotor(); estado("Leyendo tu video…", 8);
    const v = await subir(f, "/in/video" + (f.name.match(/\.\w+$/)?.[0] || ".mp4")), info = await env.probar(v);
    let musica = null; if ($("#musica-in").files[0]) musica = await subir($("#musica-in").files[0], "/in/musica.mp3");
    const subs = $("#subs").checked, cortar = $("#cortar").checked;
    let ws = [];
    if ((subs || cortar || $("#acerc").checked) && info.audio) {
      try { ws = await transcribir(v); aviso(`Transcripción: ${ws.length} palabras.`); }
      catch (e) { aviso("No se pudo transcribir (sigo sin subtítulos ni acercamientos): " + (e.message || e)); }
    }
    aviso(`Video: ${info.ancho}x${info.alto}, ${info.dur.toFixed(1)} s, audio: ${info.audio ? "sí" : "no"}.`);
    estado("Buscando dónde estás en el cuadro…", 38);
    let seguir = null;
    if (info.ancho * 1920 > info.alto * 1080) {
      await ff.exec(["-v", "error", "-i", v, "-vf", "fps=1,scale=160:90", "-f", "rawvideo", "-pix_fmt", "rgb24", "-y", "/tmp/f.raw"]);
      const raw = await ff.readFile("/tmp/f.raw"), fr = []; for (let i = 0; i + 43200 <= raw.length; i += 43200) fr.push(raw.subarray(i, i + 43200));
      seguir = ia.seguirPersona(fr, 160, 90);
    }
    if (subs && ws.length) await ff.writeFile("/tmp/subs.ass", new TextEncoder().encode(motor.construirAss(ws)));
    const estilo = $("#estilo").value;
    const P = ia.reelHablado(info, ws, { video: v, seguir, cortar, gancho: $("#gancho").value.trim() || null, musica: musica && !$("#trae-musica").checked ? musica : null,
      subtitulos: subs && ws.length ? "/tmp/subs.ass" : null, lut: estilo === "natural" ? null : `luts/${estilo}.cube`, acercamientos: $("#acerc").checked });
    estado("Editando: color, voz, acercamientos…", 45);
    mostrar(await render(P, "reel.mp4", $("#calidad").value), P, "reel-megamotor.mp4");
  } catch (e) { fallo(e); } finally { trabajando(false); }
};

$("#ir-montaje").onclick = async () => {
  const fs_ = [...$("#fotos-in").files], m = $("#musica2-in").files[0];
  if (!fs_.length || !m) return estado("Elige fotos o videos y una música.", 0), ($("#progreso").hidden = false);
  trabajando(true); $("#barra").classList.remove("mal");
  try {
    await cargarMotor(); estado("Leyendo tus archivos…", 8);
    const medios = []; for (const [i, f] of fs_.entries()) { const ext = f.name.match(/\.\w+$/)?.[0] || ".jpg"; medios.push({ nombre: await subir(f, `/in/m${i}${ext}`), imagen: /^image\//.test(f.type) }); }
    const mus = await subir(m, "/in/musica" + (m.name.match(/\.\w+$/)?.[0] || ".mp3"));
    estado("Escuchando el ritmo de la música…", 25);
    const rt = ia.ritmo(await pcm(mus, 22050, 180));
    const P = ia.montajeRitmo(medios, rt, { musica: mus, golpes: +$("#golpes").value, duracion: +$("#duracion").value || null });
    estado(`${rt.bpm} BPM · ${P.pistas_video[0].length} cortes. Editando…`, 40);
    mostrar(await render(P, "montaje.mp4", $("#calidad2").value), P, "montaje-megamotor.mp4");
  } catch (e) { fallo(e); } finally { trabajando(false); }
};

$("#ir-json").onclick = async () => {
  const files = [...$("#json-medios").files]; trabajando(true); $("#barra").classList.remove("mal");
  try {
    const P = JSON.parse($("#json").value); await cargarMotor(); estado("Subiendo tus archivos…", 10);
    for (const f of files) await subir(f, "/in/" + f.name);
    P.medios = Object.fromEntries(Object.entries(P.medios || {}).map(([k, v]) => [k, "/in/" + String(v).split("/").pop()]));
    mostrar(await render(P, "proyecto.mp4", "alta"), P, "proyecto-megamotor.mp4");
  } catch (e) { fallo(e); } finally { trabajando(false); }
};

document.querySelectorAll(".pest").forEach(b => b.onclick = () => {
  document.querySelectorAll(".pest").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll(".modo").forEach(m => m.hidden = m.id !== b.dataset.modo);
});
document.querySelectorAll("input[type=file]").forEach(i => i.addEventListener("change", () => {
  const l = i.closest("label").querySelector(".nombre"); if (l) l.textContent = i.files.length > 1 ? `${i.files.length} archivos` : (i.files[0]?.name || "");
}));
$("#aislado").textContent = self.crossOriginIsolated ? "" : "Tu navegador no permite el modo rápido; funcionará más lento.";
