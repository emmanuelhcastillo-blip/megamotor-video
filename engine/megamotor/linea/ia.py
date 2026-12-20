"""La IA del motor: escucha, mira y propone la edición. Todo local y gratis.
- palabras(): transcripción con el momento de cada palabra (Parakeet v3 vía sherpa-onnx).
- ritmo(): tempo y golpes de una música (para cortar al ritmo).
- escenas(): cortes de cámara de un video.
- seguir_persona(): dónde está la persona en el cuadro, para reencuadrar 16:9 → 9:16.
- reel_hablado() y montaje_ritmo(): escriben un proyecto de línea de tiempo listo para revisar y renderizar."""
import json, os, pathlib, re, subprocess
import numpy as np

MODELOS = pathlib.Path(os.environ.get("MEGAMOTOR_MODELOS", pathlib.Path.home() / "modelos"))
PARAKEET = MODELOS / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
MULETILLAS = {"eh", "ehh", "em", "emm", "mm", "mmm", "ah", "ahh", "este", "esteee", "osea"}


def _pcm(ruta, sr):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ruta), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    return np.frombuffer(p.stdout, np.float32)


def palabras(ruta):
    import sherpa_onnx
    d = PARAKEET
    if not d.exists():
        raise SystemExit(f"Falta el modelo de palabras en {d}. Corre: instalar-nivel.sh --transcribir")
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(d / "encoder.int8.onnx"), decoder=str(d / "decoder.int8.onnx"),
                                                        joiner=str(d / "joiner.int8.onnx"), tokens=str(d / "tokens.txt"),
                                                        model_type="nemo_transducer", num_threads=os.cpu_count() or 2)
    a = _pcm(ruta, 16000); out = []
    # por tramos de 25 s cortados en silencios, para no gastar memoria en videos largos
    paso, i = 16000 * 25, 0
    while i < len(a):
        j = min(len(a), i + paso)
        if j < len(a):
            ventana = np.abs(a[j - 16000 * 3:j]).reshape(-1, 400).mean(1); j = j - 16000 * 3 + int(np.argmin(ventana)) * 400
        s = rec.create_stream(); s.accept_waveform(16000, a[i:j]); rec.decode_stream(s); r = s.result
        ts = list(r.timestamps) + [(j - i) / 16000]; cur = None
        for k, tok in enumerate(r.tokens):
            if tok.startswith(("▁", " ")) or cur is None:
                if cur: out.append(cur)
                cur = {"w": tok.replace("▁", "").strip(), "ini": round(i / 16000 + ts[k], 3), "fin": round(i / 16000 + ts[k + 1], 3)}
            else:
                cur["w"] += tok; cur["fin"] = round(i / 16000 + ts[k + 1], 3)
        if cur: out.append(cur)
        i = j
    for w in out:
        if w["fin"] - w["ini"] > 0.9: w["fin"] = round(w["ini"] + 0.6, 3)
    return [w for w in out if w["w"]]


def ritmo(ruta, sr=22050, hop=512):
    """Devuelve {'bpm', 'golpes': [segundos], 'fuertes': [segundos]} con un seguidor de golpes por programación dinámica."""
    x = _pcm(ruta, sr)
    n = 1024; nfr = 1 + (len(x) - n) // hop
    if nfr < 8:
        return {"bpm": 0, "golpes": [], "fuertes": []}
    idx = np.arange(n)[None, :] + hop * np.arange(nfr)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * np.hanning(n), axis=1))
    lm = np.log1p(10 * mag)
    on = np.maximum(0, np.diff(lm, axis=0)).sum(1); on = np.concatenate([[0], on])
    on = on - np.convolve(on, np.ones(16) / 16, "same"); on = np.maximum(on, 0); on /= on.std() + 1e-9
    fps = sr / hop
    ac = np.correlate(on, on, "full")[len(on) - 1:]
    lags = np.arange(len(ac)); bpm_l = 60 * fps / np.maximum(lags, 1)
    peso = np.exp(-0.5 * (np.log2(bpm_l / 120) / 0.9) ** 2); peso[(bpm_l < 60) | (bpm_l > 190)] = 0
    P = int(np.argmax(ac * peso)); bpm = 60 * fps / P
    # programación dinámica (Ellis 2007)
    score = on.copy(); back = np.full(len(on), -1)
    for t in range(len(on)):
        lo, hi = max(0, t - 2 * P), t - P // 2
        if hi <= lo: continue
        prev = np.arange(lo, hi); pen = -100 * np.log((t - prev) / P) ** 2
        k = int(np.argmax(score[lo:hi] + pen)); score[t] = on[t] + score[lo + k] + pen[k]; back[t] = lo + k
    t = int(np.argmax(score[-P:])) + len(on) - P; b = []
    while t >= 0:
        b.append(t); t = back[t]
    b = np.array(b[::-1]); tiempos = (b * hop / sr).round(3).tolist()
    fuerza = on[b]; fuertes = [tiempos[i] for i in range(len(b)) if fuerza[i] > np.percentile(fuerza, 70)]
    return {"bpm": round(float(bpm), 1), "golpes": tiempos, "fuertes": fuertes}


def escenas(ruta, umbral=0.3):
    p = subprocess.run(["ffmpeg", "-v", "info", "-i", str(ruta), "-vf", f"select='gt(scene,{umbral})',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    return [round(float(x), 3) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)]


def seguir_persona(ruta, ini=0.0, dur=None, cada=1.0):
    """Centro horizontal (0–1) de la persona en el tiempo. Usa YuNet si está el modelo; si no, piel + movimiento."""
    dur = dur or float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
                                      capture_output=True, text=True).stdout or 1)
    W, H = 320, 180
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ini:.3f}", "-t", f"{dur:.3f}", "-i", str(ruta), "-vf", f"fps=1/{cada},scale={W}:{H}",
                        "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
    fr = np.frombuffer(p.stdout, np.uint8).reshape(-1, H, W, 3)
    det = None
    yunet = MODELOS / "yunet.onnx"
    try:
        import cv2
        if yunet.exists():
            det = cv2.FaceDetectorYN.create(str(yunet), "", (W, H), 0.6)
    except Exception:
        cv2 = None
    xs, prev = [], None
    for f in fr:
        x = None
        if det is not None:
            _, caras = det.detect(f)
            if caras is not None and len(caras):
                c = max(caras, key=lambda r: r[2] * r[3]); x = (c[0] + c[2] / 2) / W
        if x is None:   # piel (YCrCb) ponderada por movimiento
            f32 = f.astype(np.float32); B, G, R = f32[..., 0], f32[..., 1], f32[..., 2]
            Y = 0.299 * R + 0.587 * G + 0.114 * B; Cr = (R - Y) * 0.713 + 128; Cb = (B - Y) * 0.564 + 128
            piel = ((Cr > 135) & (Cr < 175) & (Cb > 80) & (Cb < 130) & (Y > 40)).astype(np.float32)
            mov = np.abs(f32.mean(-1) - prev.astype(np.float32).mean(-1)) / 40 if prev is not None else 0
            m = piel * (1 + np.clip(mov, 0, 2))
            col = m.sum(0)
            x = float((col * np.arange(W)).sum() / col.sum() / W) if col.sum() > 40 else 0.5
        xs.append(x); prev = f
    xs = np.array(xs) if xs else np.array([0.5])
    xs = np.convolve(np.pad(xs, 2, mode="edge"), np.ones(5) / 5, "valid")   # suavizado: sin saltos de cámara
    return [[round(i * cada, 2), round(float(np.clip(v, 0.05, 0.95)), 3)] for i, v in enumerate(xs)]


def _tramos(ws, cortar, pausa_max=0.35):
    """Tramos a conservar. Sin cortar: el video entero (regla de Emmanuel: no acortar sus videos)."""
    if not cortar:
        return None
    keep, corte = [], False
    for i, w in enumerate(ws):
        t = re.sub(r"[^\wáéíóúñü]", "", w["w"].lower())
        if t in MULETILLAS:
            corte = True; continue
        a = max(0, w["ini"] - 0.06)
        if corte and keep: keep[-1][1] = min(keep[-1][1], ws[i - 1]["ini"])
        keep.append([a, w["fin"] + 0.06, corte]); corte = False
    seg = []
    for a, b, c in keep:
        if seg and not c and a - seg[-1][1] <= pausa_max: seg[-1][1] = max(seg[-1][1], b)
        else: seg.append([a, b])
    return seg


def reel_hablado(video, ws, musica=None, gancho=None, cortar=False, subtitulos=None, lut=None, salida="reel.mp4"):
    """Edición automática de una persona hablando: reencuadre que la sigue, punch-ins en arranques de frase,
    color natural, voz limpia, música opcional con ducking, gancho opcional. Devuelve el proyecto (dict)."""
    from .compilar import probar
    info = probar(video); dur = info["dur"]
    seguir = None
    if info["ancho"] and info["ancho"] * 1920 > info["alto"] * 1080:   # más ancho que 9:16: reencuadrar siguiendo a la persona
        iw = info["ancho"] * 1920 / info["alto"]
        seguir = [[t, round(float(np.clip((x * iw - 540) / (iw - 1080), 0, 1)), 3)] for t, x in seguir_persona(video)]
    grado = {"auto": "balance", "lut": lut, "mezcla": 0.5} if lut else {"auto": "balance", "saturacion": 1.06, "contraste": 1.05}
    tramos = _tramos(ws, cortar) or [[0.0, dur]]
    # frases: arrancan tras una pausa ≥ 0.35 s; punch-in como máximo cada 4 s, alternando plano abierto y cerrado
    arranques = [w["ini"] for i, w in enumerate(ws) if i == 0 or w["ini"] - ws[i - 1]["fin"] >= 0.35]
    clips, en = [], 0.0
    for a, b in tramos:
        c = {"medio": "video", "entrada": round(a, 3), "salida": round(b, 3), "en": round(en, 3), "encuadre": "cubrir", "color_grado": grado}
        if seguir:
            c["seguir"] = [[t - a, x] for t, x in seguir if a - 1 <= t <= b + 1] or [[0, 0.5]]
        esc, ult, cerrado = [[0, 1.0, "lineal"]], -10, False
        for t in arranques:
            if a + 0.5 < t < b - 1.0 and t - ult >= 4.0:
                r = t - a; v = 1.0 if cerrado else 1.12
                esc += [[r - 0.001, 1.12 if cerrado else 1.0, "lineal"], [r + 0.04, v, "lineal"]]   # corte duro de un cuadro
                cerrado, ult = not cerrado, t
        if len(esc) > 1: c["escala"] = esc
        clips.append(c); en += b - a
    capas = []
    if gancho:
        capas.append({"tipo": "texto", "texto": gancho, "en": 0.2, "dur": 2.8, "y": 1460, "tam": 92, "caja": "black@0.55",
                      "transicion": {"entra": {"tipo": "aparecer", "dur": 0.35}, "sale": {"tipo": "disolver", "dur": 0.3}}})
    P = {"formato": {"ancho": 1080, "alto": 1920, "fps": 30}, "medios": {"video": str(video)},
         "pistas_video": [clips] + ([capas] if capas else []),
         "pistas_audio": [{"nombre": "voz", "procesos": ["limpiar", "voz"], "clips": []}], "voz_procesos": ["limpiar", "voz"],
         "master": {"lufs": -14, "pico": -1}, "salida": {"archivo": salida}}
    P["pistas_audio"] = [{"nombre": "voz", "procesos": ["limpiar", "voz"], "clips": []}]
    if musica:
        P["medios"]["musica"] = str(musica)
        P["pistas_audio"].append({"nombre": "musica", "volumen": -14, "duck": "voz",
                                  "clips": [{"medio": "musica", "en": 0, "entrada": 0, "salida": en, "fundido_sale": 1.5}]})
    if subtitulos:
        P["subtitulos_ass"] = str(subtitulos)
    return P


def montaje_ritmo(medios, musica, golpes_por_corte=2, salida="montaje.mp4", inicio=0.0, duracion=None):
    """Fotos y videos cortados al golpe de la música. Las fotos entran deslizándose (se mueve el elemento, no el encuadre)."""
    rt = ritmo(musica); g = [t for t in rt["golpes"] if t >= inicio]
    if duracion: g = [t for t in g if t <= inicio + duracion]
    cortes = g[::golpes_por_corte]
    clips, lados = [], ["deslizar_izq", "deslizar_arriba", "deslizar_der", "deslizar_abajo"]
    for i, (a, b) in enumerate(zip(cortes, cortes[1:])):
        m = medios[i % len(medios)]; en = round(a - inicio, 3); d = round(b - a, 3)
        es_img = pathlib.Path(m).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        c = {"medio": m, "en": en, "encuadre": "cubrir", "color_grado": {"auto": "balance", "saturacion": 1.08}}
        if es_img: c.update({"dur": d, "transicion": {"entra": {"tipo": lados[i % 4], "dur": min(0.35, d / 2)}}})
        else: c.update({"entrada": 0, "salida": d})
        clips.append(c)
    total = round(cortes[-1] - inicio, 3) if cortes else 0
    return {"formato": {"ancho": 1080, "alto": 1920, "fps": 30, "fondo": "#0b0b0f", "duracion": total},
            "medios": {"musica": str(musica)}, "pistas_video": [clips],
            "pistas_audio": [{"nombre": "musica", "clips": [{"medio": "musica", "en": 0, "entrada": inicio, "salida": inicio + total, "fundido_sale": 1.0}]}],
            "master": {"lufs": -14, "pico": -1}, "salida": {"archivo": salida}, "_ritmo": {"bpm": rt["bpm"], "cortes": len(clips)}}
