"""Compila un proyecto de línea de tiempo (JSON) a UN grafo de ffmpeg y lo renderiza.
Pistas de video: la 1 abajo, la última arriba. Tiempos de fotogramas clave relativos al inicio del clip."""
import json, os, pathlib, shlex, subprocess, tempfile, time
from . import kf, color, audio

FUENTE = "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf"
FUENTES_DIR = "/mnt/project-files/recursos-diseno/fuentes"
IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def probar(ruta):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                        "-of", "json", str(ruta)], capture_output=True, text=True)
    j = json.loads(p.stdout or "{}"); st = j.get("streams", [])
    v = next((s for s in st if s.get("codec_type") == "video"), {})
    return {"ancho": v.get("width"), "alto": v.get("height"), "audio": any(s.get("codec_type") == "audio" for s in st),
            "dur": float(j.get("format", {}).get("duration") or 0)}


def buscar_fuente(nombre):
    if not nombre:
        return FUENTE
    if os.path.exists(nombre):
        return nombre
    for pat in (f"**/{nombre}.ttf", f"**/{nombre}.otf", f"**/{nombre}*.ttf", f"**/{nombre}*.otf"):
        for base in (FUENTES_DIR, "/usr/share/fonts"):
            r = sorted(pathlib.Path(base).glob(pat))
            if r:
                return str(r[0])
    return FUENTE


def q(s):
    return "'" + str(s).replace("'", r"'\''") + "'"


class Compilador:
    def __init__(self, proyecto, base="."):
        self.P, self.base = proyecto, pathlib.Path(base)
        f = proyecto.get("formato", {})
        self.W, self.H, self.F = int(f.get("ancho", 1080)), int(f.get("alto", 1920)), int(f.get("fps", 30))
        self.fondo = f.get("fondo", "black")
        self.ins, self.grafo, self.n = [], [], 0
        self.medios = proyecto.get("medios", {})
        self.pistas_aud = {}
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="linea-"))

    def ruta(self, m):
        r = self.medios.get(m, m)
        p = pathlib.Path(r)
        return str(p if p.is_absolute() else (self.base / p).resolve())

    def etiqueta(self, pref):
        self.n += 1
        return f"{pref}{self.n}"

    def entrada(self, args):
        self.ins.append(args)
        return len(self.ins) - 1

    # ---------- clips visuales ----------
    def clip_visual(self, c):
        W, H, F = self.W, self.H, self.F
        tipo = c.get("tipo")
        info = None
        if not tipo:
            r = self.ruta(c["medio"])
            tipo = "imagen" if pathlib.Path(r).suffix.lower() in IMG else "video"
        en = float(c.get("en", 0)); vel = float(c.get("velocidad", 1.0))
        if tipo == "video":
            r = self.ruta(c["medio"]); info = probar(r)
            ini = float(c.get("entrada", 0)); fin = min(float(c.get("salida", info["dur"])), info["dur"])
            dur = (fin - ini) / vel
            k = self.entrada(["-ss", f"{ini:.3f}", "-t", f"{fin - ini:.3f}", "-i", r])
            f = [f"setpts=(PTS-STARTPTS)/{vel:.4f}", f"fps={F}"]
            sw, sh = info["ancho"], info["alto"]
        else:
            dur = float(c["dur"])
            if tipo == "imagen":
                r = self.ruta(c["medio"]); info = probar(r)
                k = self.entrada(["-loop", "1", "-framerate", str(F), "-t", f"{dur:.3f}", "-i", r]); sw, sh = info["ancho"], info["alto"]
            else:  # color o texto: lienzo del tamaño del cuadro
                col = c.get("color", "black@0.0") if tipo == "texto" else c.get("color", "black")
                k = self.entrada(["-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"color=c={col}:s={W}x{H}:r={F},format=rgba"]); sw, sh = W, H
            f = ["setpts=PTS-STARTPTS", f"fps={F}"]
        if tipo == "texto":
            tf = self.tmp / f"t{self.n}.txt"; tf.write_text(c.get("texto", ""), encoding="utf-8")
            d = [f"textfile={q(tf)}", f"fontfile={q(buscar_fuente(c.get('fuente')))}", f"fontsize={int(c.get('tam', 96))}",
                 f"fontcolor={c.get('color_texto', 'white')}", "x=(w-text_w)/2", "y=(h-text_h)/2",
                 f"line_spacing={int(c.get('interlineado', 8))}", "fix_bounds=1"]
            if c.get("borde"):
                d += [f"borderw={int(c['borde'])}", f"bordercolor={c.get('color_borde', 'black')}"]
            if c.get("sombra"):
                d += ["shadowx=4", "shadowy=6", "shadowcolor=black@0.55"]
            if c.get("caja"):
                d += ["box=1", f"boxcolor={c['caja']}", f"boxborderw={int(c.get('margen_caja', 28))}"]
            f += ["format=rgba", "drawtext=" + ":".join(d)]
        # encuadre
        enc = c.get("encuadre", "cubrir" if tipo == "video" else ("libre" if tipo in ("imagen", "texto") else "cubrir"))
        if enc == "cubrir" and tipo != "texto":
            fx, fy = c.get("centro", [0.5, 0.5])
            if c.get("seguir"):   # reencuadre que sigue a la persona: [[t, fx], ...] en tiempo del clip
                fx = "(" + kf.expr([[k[0], k[1], "suave"] for k in c["seguir"]]) + ")"
            f += [f"scale={W}:{H}:force_original_aspect_ratio=increase", f"crop={W}:{H}:'(iw-{W})*{fx}':'(ih-{H})*{fy}'"]; bw, bh = W, H
        elif enc == "contener" and tipo != "texto":
            f.append(f"scale={W}:{H}:force_original_aspect_ratio=decrease")
            s = min(W / sw, H / sh); bw, bh = int(sw * s) // 2 * 2, int(sh * s) // 2 * 2
        elif "ancho" in c and tipo != "texto":
            bw = int(c["ancho"]) // 2 * 2; bh = int(round(sh * bw / sw / 2)) * 2
            f.append(f"scale={bw}:{bh}")
        else:
            bw, bh = sw, sh
        # color
        if c.get("color_grado") and tipo in ("video", "imagen"):
            ini = float(c.get("entrada", 0)); lut = color.lut_de_grado(c["color_grado"], self.ruta(c["medio"]), ini, min(dur * vel, 20))
            if lut:
                f.append(f"lut3d=file={q(lut)}")
        # efectos
        f += self.efectos(c.get("efectos", []))
        f.append("format=rgba")
        if c.get("efectos") and any(e.get("tipo") == "croma" for e in c["efectos"]):
            e = next(e for e in c["efectos"] if e.get("tipo") == "croma")
            f.append(f"colorkey={e.get('color', '0x00FF00')}:{e.get('similitud', 0.3)}:{e.get('mezcla', 0.08)}")
        if float(c.get("opacidad", 1)) < 1:
            f.append(f"colorchannelmixer=aa={float(c['opacidad']):.3f}")
        # pasar a tiempo de la línea
        f.append(f"setpts=PTS+{en:.4f}/TB")
        fin = en + dur
        tr = c.get("transicion", {}); te, ts = tr.get("entra", {}), tr.get("sale", {})
        if te.get("tipo") in ("disolver", "aparecer"):
            f.append(f"fade=t=in:st={en:.3f}:d={float(te.get('dur', 0.4)):.3f}:alpha=1")
        if ts.get("tipo") in ("disolver", "aparecer"):
            d = float(ts.get("dur", 0.4)); f.append(f"fade=t=out:st={fin - d:.3f}:d={d:.3f}:alpha=1")
        # escala y rotación animadas (tamaño de salida fijo para no romper la superposición)
        esc = kf.desplazar(c.get("escala", 1), en)
        if kf.es_animado(esc) or float(kf.maximo(esc)) != 1.0:
            smax = max(kf.maximo(esc), 1.0)
            pw, ph = int(bw * smax + 3) // 2 * 2, int(bh * smax + 3) // 2 * 2
            e = kf.expr(esc)
            f += [f"scale=w='max(2,trunc(iw*({e})/2)*2)':h='max(2,trunc(ih*({e})/2)*2)':eval=frame",
                  f"pad=w={pw}:h={ph}:x='(ow-iw)/2':y='(oh-ih)/2':color=black@0:eval=frame"]
        rot = kf.desplazar(c.get("rotacion", 0), en)
        if kf.es_animado(rot) or float(rot) != 0:
            f.append(f"rotate=a='({kf.expr(rot)})*PI/180':c=none:ow='hypot(iw,ih)':oh='hypot(iw,ih)'")
        lab = self.etiqueta("v")
        self.grafo.append(f"[{k}:v]" + ",".join(f) + f"[{lab}]")
        # posición (centro del clip) con deslizamientos de transición
        X = kf.expr(kf.desplazar(c.get("x", W / 2), en)); Y = kf.expr(kf.desplazar(c.get("y", H / 2), en))
        ox, oy = self.desliz(te, en, X, Y, True), self.desliz(ts, fin, X, Y, False)
        xexp = f"({X})+({ox[0]})+({oy[0]})-w/2"; yexp = f"({Y})+({ox[1]})+({oy[1]})-h/2"
        if te.get("tipo") == "aparecer":
            d = float(te.get("dur", 0.4)); yexp += f"+40*(1-clip((t-{en:.3f})/{d:.3f},0,1))"
        # audio enlazado
        if tipo == "video" and c.get("audio", "voz") and info and info["audio"]:
            da = dur - float(c.get("_cola", 0))   # en un disolver cruzado la voz no se solapa
            af = [f"asetpts=PTS-STARTPTS"] + audio.tempo(vel) + [f"atrim=0:{da:.3f}", f"volume={float(c.get('volumen', 0)):.2f}dB",
                  "afade=t=in:d=0.015", f"afade=t=out:st={max(da - 0.02, 0):.3f}:d=0.02", f"adelay={int(en * 1000)}:all=1"]
            self.pistas_aud.setdefault(c.get("audio", "voz"), []).append((k, af))
        return lab, xexp, yexp, en, fin

    def desliz(self, t, cuando, X, Y, entra):
        tipo = t.get("tipo", "")
        if not tipo.startswith("deslizar"):
            return ("0", "0")
        d = float(t.get("dur", 0.45))
        p = f"clip((t-{cuando:.3f})/{d:.3f},0,1)" if entra else f"clip((t-({cuando - d:.3f}))/{d:.3f},0,1)"
        resto = f"(1-(1-pow(1-{p},3)))" if entra else f"pow({p},3)"   # entra frenando, sale acelerando
        lado = tipo.split("_")[-1]
        if lado == "izq":     # se mueve hacia la izquierda: entra por la derecha
            return (f"({self.W}-({X})+w/2)*{resto}" if entra else f"-(({X})+w/2)*{resto}", "0")
        if lado == "der":
            return (f"-(({X})+w/2)*{resto}" if entra else f"({self.W}-({X})+w/2)*{resto}", "0")
        if lado == "arriba":
            return ("0", f"({self.H}-({Y})+h/2)*{resto}" if entra else f"-(({Y})+h/2)*{resto}")
        if lado == "abajo":
            return ("0", f"-(({Y})+h/2)*{resto}" if entra else f"({self.H}-({Y})+h/2)*{resto}")
        return ("0", "0")

    def efectos(self, lista):
        f = []
        for e in lista:
            t, x = e.get("tipo"), e.get("fuerza", 1)
            if t == "desenfoque": f.append(f"gblur=sigma={float(x) * 8:.2f}")
            elif t == "nitidez": f.append(f"unsharp=5:5:{float(x):.2f}")
            elif t == "vineta": f.append(f"vignette=a={0.3 + 0.4 * float(x):.3f}")
            elif t == "grano": f.append(f"noise=alls={int(6 * float(x))}:allf=t")
            elif t == "byn": f.append("hue=s=0")
            elif t == "espejo": f.append("hflip")
            elif t == "recorte": f.append(f"crop=iw-{e.get('izq', 0)}-{e.get('der', 0)}:ih-{e.get('arriba', 0)}-{e.get('abajo', 0)}:{e.get('izq', 0)}:{e.get('arriba', 0)}")
            elif t == "estabilizar": f.append("deshake")
            elif t == "ff": f.append(e["filtro"])
        return f

    # ---------- audio ----------
    def clips_audio(self):
        for p in self.P.get("pistas_audio", []):
            for c in p.get("clips", []):
                r = self.ruta(c["medio"]); info = probar(r)
                ini = float(c.get("entrada", 0)); fin = float(c.get("salida", info["dur"])); vel = float(c.get("velocidad", 1))
                en = float(c.get("en", 0)); dur = (fin - ini) / vel
                k = self.entrada(["-ss", f"{ini:.3f}", "-t", f"{fin - ini:.3f}", "-i", r])
                fe, fs = float(c.get("fundido_entra", 0.02)), float(c.get("fundido_sale", 0.02))
                af = ["asetpts=PTS-STARTPTS"] + audio.tempo(vel) + [f"volume={float(c.get('volumen', 0)):.2f}dB",
                      f"afade=t=in:d={fe:.3f}", f"afade=t=out:st={max(dur - fs, 0):.3f}:d={fs:.3f}", f"adelay={int(en * 1000)}:all=1"]
                self.pistas_aud.setdefault(p["nombre"], []).append((k, af))

    def mezcla(self, total):
        conf = {p["nombre"]: p for p in self.P.get("pistas_audio", [])}
        conf.setdefault("voz", {"nombre": "voz", "procesos": self.P.get("voz_procesos", ["voz"])})
        salidas = {}
        for nombre, clips in self.pistas_aud.items():
            labs = []
            for k, af in clips:
                l = self.etiqueta("a"); self.grafo.append(f"[{k}:a]" + ",".join(af) + f"[{l}]"); labs.append(l)
            l = self.etiqueta("t")
            cad = audio.cadena_pista(conf.get(nombre, {}).get("procesos", []))
            cad.append(f"volume={float(conf.get(nombre, {}).get('volumen', 0)):.2f}dB")
            mix = "".join(f"[{x}]" for x in labs) + (f"amix=inputs={len(labs)}:normalize=0:duration=longest:dropout_transition=0," if len(labs) > 1 else "anull,")
            self.grafo.append(mix + ",".join(cad) + f"[{l}]"); salidas[nombre] = l
        # ducking
        for nombre, p in conf.items():
            fuente = p.get("duck")
            if nombre in salidas and fuente in salidas:
                a, b, d = self.etiqueta("sc"), self.etiqueta("sc"), self.etiqueta("dk")
                self.grafo.append(f"[{salidas[fuente]}]asplit=2[{a}][{b}]")
                fz = float(p.get("fuerza_duck", 1.0))
                self.grafo.append(f"[{salidas[nombre]}][{b}]sidechaincompress=threshold={0.03 / fz:.4f}:ratio={6 + 6 * fz:.1f}:attack=20:release=400[{d}]")
                salidas[fuente], salidas[nombre] = a, d
        m = self.P.get("master", {})
        if not salidas:
            k = self.entrada(["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
            self.grafo.append(f"[{k}:a]anull[aout]"); return
        ls = list(salidas.values())
        mix = "".join(f"[{x}]" for x in ls) + (f"amix=inputs={len(ls)}:normalize=0:duration=longest," if len(ls) > 1 else "")
        self.grafo.append(mix + ",".join(audio.master(m.get("lufs", -14), m.get("pico", -1.0)) + [f"apad", f"atrim=0:{total:.3f}"]) + "[aout]")

    # ---------- todo ----------
    def compilar(self):
        capas = []
        for pista in self.P.get("pistas_video", []):
            orden = sorted((dict(c) for c in pista), key=lambda c: float(c.get("en", 0)))
            for a, b in zip(orden, orden[1:]):   # disolver cruzado: el clip anterior se alarga bajo el que entra
                te = b.get("transicion", {}).get("entra", {})
                if te.get("tipo") in ("disolver", "aparecer") or str(te.get("tipo", "")).startswith("deslizar"):
                    d = float(te.get("dur", 0.4))
                    if "dur" in a: a["dur"] = float(a["dur"]) + d
                    else: a["salida"] = float(a.get("salida", 1e9)) + d * float(a.get("velocidad", 1)); a["_cola"] = d
            for c in orden:
                capas.append(self.clip_visual(c))
        self.clips_audio()
        total = float(self.P.get("formato", {}).get("duracion", 0)) or max((c[4] for c in capas), default=1.0)
        k = self.entrada(["-f", "lavfi", "-t", f"{total:.3f}", "-i", f"color=c={self.fondo}:s={self.W}x{self.H}:r={self.F}"])
        prev = f"{k}:v"
        for lab, x, y, en, fin in capas:
            o = self.etiqueta("o")
            self.grafo.append(f"[{prev}][{lab}]overlay=x='{x}':y='{y}':eval=frame:eof_action=pass:enable='between(t,{en:.3f},{fin:.3f})'[{o}]")
            prev = o
        sub = self.P.get("subtitulos_ass")
        if sub:
            self.grafo.append(f"[{prev}]ass={q(self.ruta(sub))},format=yuv420p[vout]")
        else:
            self.grafo.append(f"[{prev}]format=yuv420p[vout]")
        self.mezcla(total)
        return total


def render(proyecto_json, salida=None, borrador=False, revisar=True):
    p = pathlib.Path(proyecto_json); P = json.loads(p.read_text(encoding="utf-8"))
    C = Compilador(P, p.parent); total = C.compilar()
    s = P.get("salida", {}); out = pathlib.Path(salida or s.get("archivo") or p.with_suffix(".mp4"))
    if not out.is_absolute(): out = (p.parent / out).resolve()
    script = C.tmp / "grafo.txt"; script.write_text(";\n".join(C.grafo), encoding="utf-8")
    cmd = ["ffmpeg", "-y", "-v", "error", "-stats_period", "5"]
    for a in C.ins: cmd += a
    vmap = "[vout]"
    if borrador:
        script.write_text(";\n".join(C.grafo) + f";\n[vout]scale=iw/2:-2[vb]", encoding="utf-8"); vmap = "[vb]"
    cmd += ["-filter_complex_script", str(script), "-map", vmap, "-map", "[aout]", "-t", f"{total:.3f}", "-r", str(C.F),
            "-c:v", "libx264", "-preset", "ultrafast" if borrador else s.get("preset", "veryfast"),
            "-crf", str(28 if borrador else s.get("crf", 18)), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    t0 = time.time(); r = subprocess.run(cmd, capture_output=True, text=True); secs = time.time() - t0
    (C.tmp / "comando.txt").write_text(" ".join(shlex.quote(x) for x in cmd))
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg falló (grafo en {script}):\n{r.stderr[-2500:]}")
    rep = {"salida": str(out), "segundos_render": round(secs, 1), "duracion": round(total, 2), "clips": len(C.grafo), "grafo": str(script)}
    if revisar:
        from . import qc
        rep["revision"] = qc.revisar(out)
    return rep
