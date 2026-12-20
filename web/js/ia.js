// Megamotor Web · la IA del motor (port de engine/megamotor/linea/ia.py). Funciones puras: se prueban en Node.
const MULETILLAS = new Set(["eh", "ehh", "em", "emm", "mm", "mmm", "ah", "ahh", "este", "esteee", "osea"]);

// ---------- dónde está la persona (piel + movimiento), frames rgb de w×h ----------
export function seguirPersona(frames, w, h, cada = 1) {
  const xs = []; let prev = null;
  for (const f of frames) {
    const col = new Float32Array(w); let tot = 0;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 3, R = f[i], G = f[i + 1], B = f[i + 2];
      const Y = 0.299 * R + 0.587 * G + 0.114 * B, Cr = (R - Y) * 0.713 + 128, Cb = (B - Y) * 0.564 + 128;
      if (Cr > 135 && Cr < 175 && Cb > 80 && Cb < 130 && Y > 40) {
        let mv = 1;
        if (prev) mv += Math.min(Math.abs((R + G + B) - (prev[i] + prev[i + 1] + prev[i + 2])) / 120, 2);
        col[x] += mv; tot += mv;
      }
    }
    let cx = 0.5; if (tot > 40) { let s = 0; for (let x = 0; x < w; x++) s += col[x] * x; cx = s / tot / w; }
    xs.push(cx); prev = f;
  }
  const sm = xs.map((_, i) => { let s = 0, n = 0; for (let j = i - 2; j <= i + 2; j++) { const k = Math.min(Math.max(j, 0), xs.length - 1); s += xs[k]; n++; } return s / n; });
  return sm.map((v, i) => [+(i * cada).toFixed(2), +Math.min(Math.max(v, 0.05), 0.95).toFixed(3)]);
}

// ---------- ritmo: tempo y golpes (Ellis 2007) ----------
function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) { let b = n >> 1; for (; j & b; b >>= 1) j ^= b; j ^= b; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; } }
  for (let len = 2; len <= n; len <<= 1) { const a = -2 * Math.PI / len, wr = Math.cos(a), wi = Math.sin(a);
    for (let i = 0; i < n; i += len) { let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) { const ur = re[i + k], ui = im[i + k], vr = re[i + k + len / 2] * cr - im[i + k + len / 2] * ci, vi = re[i + k + len / 2] * ci + im[i + k + len / 2] * cr;
        re[i + k] = ur + vr; im[i + k] = ui + vi; re[i + k + len / 2] = ur - vr; im[i + k + len / 2] = ui - vi; const t = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = t; } } }
}
export function ritmo(x, sr = 22050, hop = 512) {
  const n = 1024, nfr = 1 + Math.floor((x.length - n) / hop); if (nfr < 8) return { bpm: 0, golpes: [], fuertes: [] };
  const han = Float32Array.from({ length: n }, (_, i) => 0.5 - 0.5 * Math.cos(2 * Math.PI * i / n));
  let prev = null; const on = new Float32Array(nfr);
  for (let t = 0; t < nfr; t++) {
    const re = new Float32Array(n), im = new Float32Array(n);
    for (let i = 0; i < n; i++) re[i] = x[t * hop + i] * han[i];
    fft(re, im); const lm = new Float32Array(n / 2 + 1);
    for (let i = 0; i <= n / 2; i++) lm[i] = Math.log1p(10 * Math.hypot(re[i], im[i]));
    if (prev) { let s = 0; for (let i = 0; i <= n / 2; i++) s += Math.max(0, lm[i] - prev[i]); on[t] = s; }
    prev = lm;
  }
  const loc = new Float32Array(nfr); for (let t = 0; t < nfr; t++) { let s = 0, c = 0; for (let j = t - 8; j < t + 8; j++) if (j >= 0 && j < nfr) { s += on[j]; c++; } loc[t] = Math.max(0, on[t] - s / c); }
  let mu = 0; for (const v of loc) mu += v; mu /= nfr; let sd = 0; for (const v of loc) sd += (v - mu) ** 2; sd = Math.sqrt(sd / nfr) + 1e-9;
  for (let t = 0; t < nfr; t++) loc[t] /= sd;
  const fps = sr / hop; let best = 0, P = 20;
  for (let lag = Math.floor(60 * fps / 190); lag <= Math.ceil(60 * fps / 60); lag++) {
    let s = 0; for (let t = lag; t < nfr; t++) s += loc[t] * loc[t - lag];
    const bpm = 60 * fps / lag, w = Math.exp(-0.5 * (Math.log2(bpm / 120) / 0.9) ** 2);
    if (s * w > best) { best = s * w; P = lag; }
  }
  const score = Float32Array.from(loc), back = new Int32Array(nfr).fill(-1);
  for (let t = 0; t < nfr; t++) { const lo = Math.max(0, t - 2 * P), hi = t - Math.floor(P / 2); let bv = -Infinity, bk = -1;
    for (let pr = lo; pr < hi; pr++) { const v = score[pr] - 100 * Math.log((t - pr) / P) ** 2; if (v > bv) { bv = v; bk = pr; } }
    if (bk >= 0) { score[t] = loc[t] + bv; back[t] = bk; } }
  let t = nfr - P, mx = -Infinity; for (let i = nfr - P; i < nfr; i++) if (score[i] > mx) { mx = score[i]; t = i; }
  const b = []; while (t >= 0) { b.push(t); t = back[t]; } b.reverse();
  const golpes = b.map(i => +(i * hop / sr).toFixed(3)), fz = b.map(i => loc[i]), u = [...fz].sort((a, c) => a - c)[Math.floor(fz.length * 0.7)];
  return { bpm: +(60 * fps / P).toFixed(1), golpes, fuertes: golpes.filter((_, i) => fz[i] > u) };
}

// ---------- tramos sin pausas ni muletillas ----------
export function tramos(ws, pausaMax = 0.35) {
  const keep = []; let corte = false;
  ws.forEach((w, i) => {
    const t = w.w.toLowerCase().replace(/[^\wáéíóúñü]/g, "");
    if (MULETILLAS.has(t)) { corte = true; return; }
    if (corte && keep.length) keep[keep.length - 1][1] = Math.min(keep[keep.length - 1][1], ws[i - 1].ini);
    keep.push([Math.max(0, w.ini - 0.06), w.fin + 0.06, corte]); corte = false;
  });
  const seg = [];
  for (const [a, b, c] of keep) { if (seg.length && !c && a - seg[seg.length - 1][1] <= pausaMax) seg[seg.length - 1][1] = Math.max(seg[seg.length - 1][1], b); else seg.push([a, b]); }
  return seg;
}

// ---------- edición automática de una persona hablando ----------
export function reelHablado(info, ws, o = {}) {
  const grado = o.lut ? { auto: "balance", lut: o.lut, mezcla: o.mezcla ?? 0.5 } : { auto: "balance", saturacion: 1.06, contraste: 1.05 };
  let seguir = null;
  if (o.seguir && info.ancho * 1920 > info.alto * 1080) { const iw = info.ancho * 1920 / info.alto;
    seguir = o.seguir.map(([t, x]) => [t, +Math.min(Math.max((x * iw - 540) / (iw - 1080), 0), 1).toFixed(3)]); }
  const tr = o.cortar && ws.length ? tramos(ws) : [[0, info.dur]];
  const arr = ws.filter((w, i) => i === 0 || w.ini - ws[i - 1].fin >= 0.35).map(w => w.ini);
  const clips = []; let en = 0;
  for (const [a, b] of tr) {
    const c = { medio: "video", entrada: +a.toFixed(3), salida: +b.toFixed(3), en: +en.toFixed(3), encuadre: "cubrir", color_grado: grado };
    if (seguir) { const s = seguir.filter(([t]) => t >= a - 1 && t <= b + 1).map(([t, x]) => [+(t - a).toFixed(2), x]); c.seguir = s.length ? s : [[0, 0.5]]; }
    if (o.acercamientos !== false) {
      const esc = [[0, 1, "lineal"]]; let ult = -10, cerrado = false;
      for (const t of arr) if (t > a + 0.5 && t < b - 1 && t - ult >= 4) { const r = t - a;
        esc.push([r - 0.001, cerrado ? 1.12 : 1, "lineal"], [r + 0.04, cerrado ? 1 : 1.12, "lineal"]); cerrado = !cerrado; ult = t; }
      if (esc.length > 1) c.escala = esc;
    }
    clips.push(c); en += b - a;
  }
  const capas = o.gancho ? [{ tipo: "texto", texto: o.gancho, en: 0.2, dur: 2.8, y: 1460, tam: 92, caja: "black@0.55",
    transicion: { entra: { tipo: "aparecer", dur: 0.35 }, sale: { tipo: "disolver", dur: 0.3 } } }] : [];
  const P = { formato: { ancho: 1080, alto: 1920, fps: 30 }, medios: { video: o.video || "video" }, pistas_video: [clips, ...(capas.length ? [capas] : [])],
    pistas_audio: [{ nombre: "voz", procesos: o.limpiar === false ? ["voz"] : ["limpiar", "voz"], clips: [] }], master: { lufs: -14, pico: -1 } };
  if (o.musica) { P.medios.musica = o.musica; P.pistas_audio.push({ nombre: "musica", volumen: -14, duck: "voz", clips: [{ medio: "musica", en: 0, entrada: 0, salida: +en.toFixed(3), fundido_sale: 1.5 }] }); }
  if (o.subtitulos) P.subtitulos_ass = o.subtitulos;
  return P;
}

// ---------- montaje al ritmo ----------
export function montajeRitmo(medios, rt, o = {}) {
  const ini = o.inicio || 0, golpes = o.golpes || 2;
  let g = rt.golpes.filter(t => t >= ini); if (o.duracion) g = g.filter(t => t <= ini + o.duracion);
  const cortes = g.filter((_, i) => i % golpes === 0), lados = ["deslizar_izq", "deslizar_arriba", "deslizar_der", "deslizar_abajo"], clips = [];
  for (let i = 0; i + 1 < cortes.length; i++) {
    const m = medios[i % medios.length], en = +(cortes[i] - ini).toFixed(3), d = +(cortes[i + 1] - cortes[i]).toFixed(3);
    const c = { medio: m.nombre, en, encuadre: "cubrir", color_grado: { auto: "balance", saturacion: 1.08 } };
    if (m.imagen) Object.assign(c, { dur: d, transicion: { entra: { tipo: lados[i % 4], dur: Math.min(0.35, d / 2) } } }); else Object.assign(c, { entrada: 0, salida: d });
    clips.push(c);
  }
  const total = cortes.length ? +(cortes[cortes.length - 1] - ini).toFixed(3) : 0;
  return { formato: { ancho: 1080, alto: 1920, fps: 30, fondo: "#0b0b0f", duracion: total }, medios: { musica: o.musica || "musica" }, pistas_video: [clips],
    pistas_audio: [{ nombre: "musica", clips: [{ medio: "musica", en: 0, entrada: ini, salida: ini + total, fundido_sale: 1 }] }], master: { lufs: -14, pico: -1 } };
}
