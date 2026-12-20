// Megamotor Web · motor de línea de tiempo (port de engine/megamotor/linea a JavaScript).
// Compila un proyecto JSON a argumentos de ffmpeg. No depende del navegador: recibe un "entorno"
// con probar(nombre) → {ancho, alto, dur, audio} y muestras(nombre, ini, dur) → Float32Array rgb 0..1.

export const FUENTE = "/fuentes/InterDisplay-Black.otf";
export const RNNOISE = "/modelos/voz-limpia.rnnn";
const IMG = /\.(png|jpe?g|webp|bmp)$/i;

// ---------- fotogramas clave ----------
const CURVAS = {
  lineal: p => `(${p})`,
  suave: p => `if(lt(${p},0.5),4*pow(${p},3),1-pow(-2*${p}+2,3)/2)`,
  entrada: p => `pow(${p},3)`,
  salida: p => `(1-pow(1-${p},3))`,
};
const f5 = v => Number(v).toFixed(5), f4 = v => Number(v).toFixed(4), f3 = v => Number(v).toFixed(3);
export const animado = v => Array.isArray(v) && v.length > 0 && Array.isArray(v[0]);
export function expr(v, vari = "t") {
  if (!animado(v)) return f5(v);
  const pts = v.map(k => [Number(k[0]), Number(k[1]), k[2] || "suave"]).sort((a, b) => a[0] - b[0]);
  if (pts.length === 1) return f5(pts[0][1]);
  let out = f5(pts[pts.length - 1][1]);
  for (let i = pts.length - 2; i >= 0; i--) {
    const [t0, v0, c] = pts[i], [t1, v1] = pts[i + 1], d = Math.max(t1 - t0, 1e-4);
    const p = `clip((${vari}-${f4(t0)})/${f4(d)},0,1)`;
    out = `if(lt(${vari},${f4(t1)}),(${f5(v0)}+(${f5(v1 - v0)})*${(CURVAS[c] || CURVAS.suave)(p)}),${out})`;
  }
  return `if(lt(${vari},${f4(pts[0][0])}),${f5(pts[0][1])},${out})`;
}
const maximo = v => animado(v) ? Math.max(...v.map(k => k[1])) : Number(v);
const desplazar = (v, dt) => animado(v) ? v.map(k => [k[0] + dt, ...k.slice(1)]) : v;

// ---------- color tipo DaVinci (LUT 3D propio por clip) ----------
const N = 33;
const luma = (r, g, b) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
export function leerCube(txt) {
  let n = 0; const d = [];
  for (const l0 of txt.split("\n")) { const l = l0.trim();
    if (l.startsWith("LUT_3D_SIZE")) n = +l.split(/\s+/)[1];
    else if (l && /^[-\d.]/.test(l)) d.push(...l.split(/\s+/).slice(0, 3).map(Number)); }
  return { n, d: Float32Array.from(d) };
}
function cubeEn(lut, r, g, b) {
  const n = lut.n, d = lut.d, s = x => Math.min(Math.max(x, 0), 1) * (n - 1);
  const x = s(r), y = s(g), z = s(b), x0 = Math.floor(x), y0 = Math.floor(y), z0 = Math.floor(z);
  const x1 = Math.min(x0 + 1, n - 1), y1 = Math.min(y0 + 1, n - 1), z1 = Math.min(z0 + 1, n - 1), fx = x - x0, fy = y - y0, fz = z - z0;
  const at = (bi, gi, ri, c) => d[((bi * n + gi) * n + ri) * 3 + c], o = [0, 0, 0];
  for (let c = 0; c < 3; c++) {
    const c00 = at(z0, y0, x0, c) * (1 - fx) + at(z0, y0, x1, c) * fx, c01 = at(z0, y1, x0, c) * (1 - fx) + at(z0, y1, x1, c) * fx;
    const c10 = at(z1, y0, x0, c) * (1 - fx) + at(z1, y0, x1, c) * fx, c11 = at(z1, y1, x0, c) * (1 - fx) + at(z1, y1, x1, c) * fx;
    o[c] = (c00 * (1 - fy) + c01 * fy) * (1 - fz) + (c10 * (1 - fy) + c11 * fy) * fz;
  }
  return o;
}
function procesar(rgb, g, auto, lutExt) {
  let [r, gg, b] = rgb;
  if (auto.ganancia) { r *= auto.ganancia[0]; gg *= auto.ganancia[1]; b *= auto.ganancia[2]; }
  if (auto.niveles) { const [lo, hi] = auto.niveles, k = Math.max(hi - lo, 1e-3); r = (r - lo) / k; gg = (gg - lo) / k; b = (b - lo) / k; }
  if (auto.offset) { r += auto.offset[0]; gg += auto.offset[1]; b += auto.offset[2]; }
  const cl = x => Math.min(Math.max(x, 0), 1);
  let c = [cl(r), cl(gg), cl(b)].map(x => Math.pow(x, 2.2) * Math.pow(2, +(g.exposicion || 0)));
  const t = +(g.temperatura || 0) / 100, ti = +(g.tinte || 0) / 100;
  c = [c[0] * (1 + 0.12 * t), c[1] * (1 - 0.10 * ti), c[2] * (1 - 0.12 * t)].map(x => Math.pow(Math.max(x, 0), 1 / 2.2));
  const lift = g.lift || [0, 0, 0], gain = g.gain || [1, 1, 1], gam = g.gamma || [1, 1, 1];
  c = c.map((x, i) => Math.pow(Math.max(gain[i] * (x + lift[i] * (1 - x)), 0), 1 / Math.max(gam[i], 0.05)));
  const k = +(g.contraste ?? 1), pv = +(g.pivote ?? 0.435);
  if (k !== 1) c = c.map(x => pv + (x - pv) * k);
  let s = +(g.saturacion ?? 1); const vib = +(g.vibrancia || 0), l = luma(...c);
  if (vib) s *= 1 + vib * (1 - cl(Math.max(...c) - Math.min(...c)));
  c = c.map(x => cl(l + (x - l) * s));
  if (lutExt) { const m = +(g.mezcla ?? 1), o = cubeEn(lutExt, ...c); c = c.map((x, i) => x * (1 - m) + o[i] * m); }
  return c.map(cl);
}
function calcularAuto(g, px) {
  const a = {}, modo = String(g.auto || "");
  if (!px || !modo) return a;
  const n = px.length / 3;
  if (modo.includes("balance")) {
    let s = [0, 0, 0], m = 0;
    for (let i = 0; i < n; i++) { const r = px[3 * i], gg = px[3 * i + 1], b = px[3 * i + 2], l = luma(r, gg, b);
      if (l > 0.15 && l < 0.85) { s[0] += r; s[1] += gg; s[2] += b; m++; } }
    if (m > 50) { const med = s.map(x => x / m), mean = (med[0] + med[1] + med[2]) / 3;
      a.ganancia = med.map(x => 1 + (Math.min(Math.max(mean / Math.max(x, 1e-3), 0.85), 1.18) - 1) * 0.7); }
  }
  if (modo.includes("normalizar")) {
    const ls = []; for (let i = 0; i < n; i++) ls.push(luma(px[3 * i], px[3 * i + 1], px[3 * i + 2])); ls.sort((x, y) => x - y);
    const lo = ls[Math.floor(n * 0.005)], hi = ls[Math.floor(n * 0.995)], h = Math.max(hi, 0.85);
    a.niveles = [Math.min(lo, 0.08) * 0.8, h + (1 - h) * 0.2];
  }
  return a;
}
export function lutDeGrado(g, px, lutExt) {
  const auto = calcularAuto(g, px), lines = [`LUT_3D_SIZE ${N}`];
  for (let bi = 0; bi < N; bi++) for (let gi = 0; gi < N; gi++) for (let ri = 0; ri < N; ri++) {
    const o = procesar([ri / (N - 1), gi / (N - 1), bi / (N - 1)], g, auto, lutExt);
    lines.push(o.map(x => x.toFixed(5)).join(" "));
  }
  return lines.join("\n") + "\n";
}

// ---------- audio ----------
export function cadenaPista(procesos = []) {
  const f = [];
  for (const p of procesos) {
    if (p === "limpiar") f.push(`arnndn=m=${RNNOISE}`);
    else if (p === "voz") f.push("highpass=f=80", "equalizer=f=250:t=q:w=1:g=-2", "equalizer=f=3500:t=q:w=1.2:g=2.5",
      "deesser=i=0.4", "acompressor=threshold=0.09:ratio=3:attack=8:release=120:makeup=1.6");
    else if (p === "compresor") f.push("acompressor=threshold=0.12:ratio=2.5:attack=15:release=200:makeup=1.3");
    else if (p === "eq_grave") f.push("equalizer=f=90:t=q:w=0.8:g=3");
    else if (p === "eq_brillo") f.push("equalizer=f=9000:t=q:w=0.8:g=2.5");
  }
  return f;
}
function tempo(v) { const f = []; while (v > 2) { f.push("atempo=2.0"); v /= 2; } while (v < 0.5) { f.push("atempo=0.5"); v /= 0.5; }
  if (Math.abs(v - 1) > 1e-3) f.push(`atempo=${f4(v)}`); return f; }

// ---------- compilador ----------
export async function compilar(P, env) {
  const fmt = P.formato || {}, W = +(fmt.ancho || 1080), H = +(fmt.alto || 1920), F = +(fmt.fps || 30);
  const ins = [], grafo = [], archivos = {}, pistasAud = {}; let n = 0;
  const lab = p => `${p}${++n}`, entrada = a => (ins.push(a), ins.length - 1);
  const ruta = m => (P.medios || {})[m] || m;
  const lutsExt = {};
  const efectos = lista => (lista || []).flatMap(e => {
    const x = +(e.fuerza ?? 1);
    switch (e.tipo) {
      case "desenfoque": return [`gblur=sigma=${(x * 8).toFixed(2)}`];
      case "nitidez": return [`unsharp=5:5:${x.toFixed(2)}`];
      case "vineta": return [`vignette=a=${(0.3 + 0.4 * x).toFixed(3)}`];
      case "grano": return [`noise=alls=${Math.round(6 * x)}:allf=t`];
      case "byn": return ["hue=s=0"];
      case "espejo": return ["hflip"];
      default: return [];
    }
  });
  function desliz(t, cuando, X, Y, entra) {
    const tipo = (t && t.tipo) || ""; if (!tipo.startsWith("deslizar")) return ["0", "0"];
    const d = +(t.dur || 0.45);
    const p = entra ? `clip((t-${f3(cuando)})/${f3(d)},0,1)` : `clip((t-(${f3(cuando - d)}))/${f3(d)},0,1)`;
    const r = entra ? `(1-(1-pow(1-${p},3)))` : `pow(${p},3)`, lado = tipo.split("_").pop();
    if (lado === "izq") return [entra ? `(${W}-(${X})+w/2)*${r}` : `-((${X})+w/2)*${r}`, "0"];
    if (lado === "der") return [entra ? `-((${X})+w/2)*${r}` : `(${W}-(${X})+w/2)*${r}`, "0"];
    if (lado === "arriba") return ["0", entra ? `(${H}-(${Y})+h/2)*${r}` : `-((${Y})+h/2)*${r}`];
    if (lado === "abajo") return ["0", entra ? `-((${Y})+h/2)*${r}` : `(${H}-(${Y})+h/2)*${r}`];
    return ["0", "0"];
  }
  async function clipVisual(c) {
    let tipo = c.tipo, info = null, k, f, sw, sh, dur;
    if (!tipo) tipo = IMG.test(ruta(c.medio)) ? "imagen" : "video";
    const en = +(c.en || 0), vel = +(c.velocidad || 1);
    if (tipo === "video") {
      info = await env.probar(ruta(c.medio));
      const ini = +(c.entrada || 0), fin = Math.min(+(c.salida ?? info.dur), info.dur);
      dur = (fin - ini) / vel; k = entrada(["-ss", f3(ini), "-t", f3(fin - ini), "-i", ruta(c.medio)]);
      f = [`setpts=(PTS-STARTPTS)/${f4(vel)}`, `fps=${F}`]; sw = info.ancho; sh = info.alto;
    } else {
      dur = +c.dur;
      if (tipo === "imagen") { info = await env.probar(ruta(c.medio)); k = entrada(["-loop", "1", "-framerate", String(F), "-t", f3(dur), "-i", ruta(c.medio)]); sw = info.ancho; sh = info.alto; }
      else { const col = tipo === "texto" ? (c.color || "black@0.0") : (c.color || "black");
        k = `color=c=${col}:s=${W}x${H}:r=${F}:d=${f3(dur)},format=rgba`; sw = W; sh = H; }   // fuente dentro del grafo (sin -f lavfi)
      f = ["setpts=PTS-STARTPTS", `fps=${F}`];
    }
    if (tipo === "texto") {
      const tf = `/tmp/t${n}.txt`; archivos[tf] = c.texto || "";
      const d = [`textfile=${tf}`, `fontfile=${c.fuente || FUENTE}`, `fontsize=${Math.round(c.tam || 96)}`, `fontcolor=${c.color_texto || "white"}`,
        "x=(w-text_w)/2", "y=(h-text_h)/2", `line_spacing=${Math.round(c.interlineado ?? 8)}`, "fix_bounds=1"];
      if (c.borde) d.push(`borderw=${Math.round(c.borde)}`, `bordercolor=${c.color_borde || "black"}`);
      if (c.sombra) d.push("shadowx=4", "shadowy=6", "shadowcolor=black@0.55");
      if (c.caja) d.push("box=1", `boxcolor=${c.caja}`, `boxborderw=${Math.round(c.margen_caja || 28)}`);
      f.push("format=rgba", "drawtext=" + d.join(":"));
    }
    const enc = c.encuadre || (tipo === "video" || tipo === "color" ? "cubrir" : "libre"); let bw, bh;
    if (enc === "cubrir" && tipo !== "texto") {
      let [fx, fy] = c.centro || [0.5, 0.5];
      if (c.seguir) fx = "(" + expr(c.seguir.map(k => [k[0], k[1], "suave"])) + ")";
      f.push(`scale=${W}:${H}:force_original_aspect_ratio=increase`, `crop=${W}:${H}:'(iw-${W})*${fx}':'(ih-${H})*${fy}'`); bw = W; bh = H;
    } else if (enc === "contener" && tipo !== "texto") {
      f.push(`scale=${W}:${H}:force_original_aspect_ratio=decrease`); const s = Math.min(W / sw, H / sh);
      bw = Math.floor(sw * s / 2) * 2; bh = Math.floor(sh * s / 2) * 2;
    } else if (c.ancho && tipo !== "texto") { bw = Math.floor(c.ancho / 2) * 2; bh = Math.round(sh * bw / sw / 2) * 2; f.push(`scale=${bw}:${bh}`); }
    else { bw = sw; bh = sh; }
    if (c.color_grado && (tipo === "video" || tipo === "imagen")) {
      const g = c.color_grado; let ext = null;
      if (g.lut) { ext = lutsExt[g.lut] ||= leerCube(await env.leerTexto(g.lut)); }
      const px = g.auto ? await env.muestras(ruta(c.medio), +(c.entrada || 0), Math.min(dur * vel, 20)) : null;
      const lf = `/tmp/g${n}.cube`; archivos[lf] = lutDeGrado(g, px, ext); f.push(`lut3d=file=${lf}`);
    }
    f.push(...efectos(c.efectos), "format=rgba");
    if (+(c.opacidad ?? 1) < 1) f.push(`colorchannelmixer=aa=${f3(c.opacidad)}`);
    f.push(`setpts=PTS+${f4(en)}/TB`);
    const fin = en + dur, tr = c.transicion || {}, te = tr.entra || {}, ts = tr.sale || {};
    if (["disolver", "aparecer"].includes(te.tipo)) f.push(`fade=t=in:st=${f3(en)}:d=${f3(te.dur || 0.4)}:alpha=1`);
    if (["disolver", "aparecer"].includes(ts.tipo)) { const d = +(ts.dur || 0.4); f.push(`fade=t=out:st=${f3(fin - d)}:d=${f3(d)}:alpha=1`); }
    const esc = desplazar(c.escala ?? 1, en);
    if (animado(esc) || maximo(esc) !== 1) {
      const smax = Math.max(maximo(esc), 1), pw = Math.floor((bw * smax + 3) / 2) * 2, ph = Math.floor((bh * smax + 3) / 2) * 2, e = expr(esc);
      f.push(`scale=w='max(2,trunc(iw*(${e})/2)*2)':h='max(2,trunc(ih*(${e})/2)*2)':eval=frame`,
        `pad=w=${pw}:h=${ph}:x='(ow-iw)/2':y='(oh-ih)/2':color=black@0:eval=frame`);
    }
    const rot = desplazar(c.rotacion ?? 0, en);
    if (animado(rot) || +rot !== 0) f.push(`rotate=a='(${expr(rot)})*PI/180':c=none:ow='hypot(iw,ih)':oh='hypot(iw,ih)'`);
    const l = lab("v"); grafo.push((typeof k === "number" ? `[${k}:v]` : `${k},`) + f.join(",") + `[${l}]`);
    const X = expr(desplazar(c.x ?? W / 2, en)), Y = expr(desplazar(c.y ?? H / 2, en));
    const ox = desliz(te, en, X, Y, true), oy = desliz(ts, fin, X, Y, false);
    let xe = `(${X})+(${ox[0]})+(${oy[0]})-w/2`, ye = `(${Y})+(${ox[1]})+(${oy[1]})-h/2`;
    if (te.tipo === "aparecer") ye += `+40*(1-clip((t-${f3(en)})/${f3(te.dur || 0.4)},0,1))`;
    if (tipo === "video" && c.audio !== false && info && info.audio) {
      const da = dur - +(c._cola || 0);
      pistasAud[c.audio || "voz"] ||= [];
      pistasAud[c.audio || "voz"].push([k, ["asetpts=PTS-STARTPTS", ...tempo(vel), `atrim=0:${f3(da)}`, `volume=${(+(c.volumen || 0)).toFixed(2)}dB`,
        "afade=t=in:d=0.015", `afade=t=out:st=${f3(Math.max(da - 0.02, 0))}:d=0.02`, `adelay=${Math.round(en * 1000)}:all=1`]]);
    }
    return [l, xe, ye, en, fin];
  }
  const capas = [];
  for (const pista of P.pistas_video || []) {
    const orden = pista.map(c => ({ ...c })).sort((a, b) => (a.en || 0) - (b.en || 0));
    for (let i = 0; i + 1 < orden.length; i++) {   // el clip anterior queda debajo del que entra
      const a = orden[i], te = ((orden[i + 1].transicion || {}).entra) || {};
      if (["disolver", "aparecer"].includes(te.tipo) || String(te.tipo || "").startsWith("deslizar")) {
        const d = +(te.dur || 0.4);
        if (a.dur != null) a.dur = +a.dur + d; else { a.salida = +(a.salida ?? 1e9) + d * +(a.velocidad || 1); a._cola = d; }
      }
    }
    for (const c of orden) capas.push(await clipVisual(c));
  }
  for (const p of P.pistas_audio || []) for (const c of p.clips || []) {
    const info = await env.probar(ruta(c.medio)), ini = +(c.entrada || 0), fin = Math.min(+(c.salida ?? info.dur), info.dur), vel = +(c.velocidad || 1);
    const en = +(c.en || 0), dur = (fin - ini) / vel, fe = +(c.fundido_entra ?? 0.02), fs = +(c.fundido_sale ?? 0.02);
    const k = entrada(["-ss", f3(ini), "-t", f3(fin - ini), "-i", ruta(c.medio)]);
    (pistasAud[p.nombre] ||= []).push([k, ["asetpts=PTS-STARTPTS", ...tempo(vel), `volume=${(+(c.volumen || 0)).toFixed(2)}dB`,
      `afade=t=in:d=${f3(fe)}`, `afade=t=out:st=${f3(Math.max(dur - fs, 0))}:d=${f3(fs)}`, `adelay=${Math.round(en * 1000)}:all=1`]]);
  }
  const total = +(fmt.duracion || 0) || Math.max(1, ...capas.map(c => c[4]));
  grafo.push(`color=c=${fmt.fondo || "black"}:s=${W}x${H}:r=${F}:d=${f3(total)}[base]`);
  let prev = "base";
  for (const [l, x, y, en, fin] of capas) { const o = lab("o");
    grafo.push(`[${prev}][${l}]overlay=x='${x}':y='${y}':eval=frame:eof_action=pass:enable='between(t,${f3(en)},${f3(fin)})'[${o}]`); prev = o; }
  if (P.subtitulos_ass) grafo.push(`[${prev}]ass=${P.subtitulos_ass}:fontsdir=/fuentes,format=yuv420p[vout]`);
  else grafo.push(`[${prev}]format=yuv420p[vout]`);
  // mezcla
  const conf = {}; for (const p of P.pistas_audio || []) conf[p.nombre] = p;
  conf.voz ||= { nombre: "voz", procesos: P.voz_procesos || ["voz"] };
  const sal = {};
  for (const [nombre, clips] of Object.entries(pistasAud)) {
    const labs = clips.map(([k, af]) => { const l = lab("a"); grafo.push(`[${k}:a]` + af.join(",") + `[${l}]`); return l; });
    const l = lab("t"), cad = [...cadenaPista((conf[nombre] || {}).procesos), `volume=${(+((conf[nombre] || {}).volumen || 0)).toFixed(2)}dB`];
    grafo.push(labs.map(x => `[${x}]`).join("") + (labs.length > 1 ? `amix=inputs=${labs.length}:normalize=0:duration=longest:dropout_transition=0,` : "anull,") + cad.join(",") + `[${l}]`);
    sal[nombre] = l;
  }
  for (const [nombre, p] of Object.entries(conf)) {
    const fuente = p.duck;
    if (sal[nombre] && sal[fuente]) { const a = lab("sc"), b = lab("sc"), d = lab("dk"), fz = +(p.fuerza_duck || 1);
      grafo.push(`[${sal[fuente]}]asplit=2[${a}][${b}]`);
      grafo.push(`[${sal[nombre]}][${b}]sidechaincompress=threshold=${(0.03 / fz).toFixed(4)}:ratio=${(6 + 6 * fz).toFixed(1)}:attack=20:release=400[${d}]`);
      sal[fuente] = a; sal[nombre] = d; }
  }
  const m = P.master || {}, lufs = m.lufs ?? -14, pico = m.pico ?? -1;
  const master = [`alimiter=limit=${Math.pow(10, pico / 20).toFixed(3)}:level=disabled`, `loudnorm=I=${lufs}:TP=${pico}:LRA=11`, "aresample=48000", "apad", `atrim=0:${f3(total)}`];
  const ls = Object.values(sal);
  if (!ls.length) grafo.push(`anullsrc=r=48000:cl=stereo:d=${f3(total)}[aout]`);
  else grafo.push(ls.map(x => `[${x}]`).join("") + (ls.length > 1 ? `amix=inputs=${ls.length}:normalize=0:duration=longest,` : "") + master.join(",") + "[aout]");
  return { ins, grafo, archivos, total, W, H, F };
}

export function argumentos(c, salida, { borrador = false, crf = 20, preset = "veryfast", escala = 1 } = {}) {
  const a = [];
  for (const i of c.ins) a.push(...i);
  let g = c.grafo.join(";\n"), vmap = "[vout]";
  if (escala !== 1) { g += `;\n[vout]scale=trunc(iw*${escala}/2)*2:-2[vb]`; vmap = "[vb]"; }
  return { grafo: g, args: [...a, "-filter_complex_script", "/tmp/grafo.txt", "-map", vmap, "-map", "[aout]", "-t", f3(c.total), "-r", String(c.F),
    "-c:v", "libx264", "-preset", borrador ? "ultrafast" : preset, "-crf", String(borrador ? 28 : crf), "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", salida] };
}

// ---------- subtítulos karaoke (port de captions.py) ----------
const tAss = s => { let cs = Math.round(s * 100); const h = Math.floor(cs / 360000); cs -= h * 360000; const m = Math.floor(cs / 6000); cs -= m * 6000;
  const se = Math.floor(cs / 100); cs -= se * 100; return `${h}:${String(m).padStart(2, "0")}:${String(se).padStart(2, "0")}.${String(cs).padStart(2, "0")}`; };
export function construirAss(ws, { W = 1080, H = 1920, fuente = "Inter Display Black", tam = 84, maxPal = 3 } = {}) {
  const grupos = []; let cur = [];
  for (const w of ws) { if (cur.length && (cur.length >= maxPal || w.ini - cur[cur.length - 1].fin > 0.55 || /[.!?;:]$/.test(cur[cur.length - 1].w))) { grupos.push(cur); cur = []; } cur.push(w); }
  if (cur.length) grupos.push(cur);
  const esc = t => t.replace(/\\/g, "").replace(/{/g, "(").replace(/}/g, ")").replace(/\n/g, " ");
  const head = `[Script Info]\nScriptType: v4.00+\nPlayResX: ${W}\nPlayResY: ${H}\nWrapStyle: 2\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: ES,${fuente},${tam},&H0000E5FF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,6,2,8,70,70,300,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n`;
  return head + grupos.map((g, i) => `Dialogue: 0,${tAss(g[0].ini)},${tAss(Math.min(g[g.length - 1].fin + 0.05, grupos[i + 1] ? grupos[i + 1][0].ini : 1e9))},ES,,0,0,0,,` +
    g.map(w => `{\\k${Math.max(1, Math.round((w.fin - w.ini) * 100))}}${esc(w.w.toUpperCase())}`).join(" ")).join("\n") + "\n";
}
