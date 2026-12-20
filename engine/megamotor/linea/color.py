"""Color tipo DaVinci: cada clip lleva un 'grado' que se convierte en un LUT 3D propio (un solo filtro lut3d).
Parámetros: exposicion (pasos), contraste, pivote, saturacion, vibrancia, temperatura, tinte,
lift/gamma/gain [r,g,b], lut (archivo .cube) + mezcla, y automáticos: auto='balance' | 'normalizar' | 'balance+normalizar',
igualar=<archivo de referencia> (iguala la media y el contraste de cada canal con otro plano)."""
import hashlib, json, pathlib, subprocess
import numpy as np

N = 33


def muestras(archivo, ini=0.0, dur=None, n=5, ancho=160):
    """Toma n fotogramas pequeños repartidos en el tramo y devuelve un array (pixeles, 3) en 0..1."""
    ts = [ini + (dur or 1.0) * (i + 0.5) / n for i in range(n)] if dur else [ini]
    px = []
    for t in ts:
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(archivo), "-frames:v", "1",
                            "-vf", f"scale={ancho}:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        if p.stdout:
            px.append(np.frombuffer(p.stdout, np.uint8).reshape(-1, 3))
    return (np.concatenate(px).astype(np.float32) / 255.0) if px else np.full((1, 3), 0.5, np.float32)


def leer_cube(ruta):
    filas, n = [], None
    for l in pathlib.Path(ruta).read_text().splitlines():
        l = l.strip()
        if l.startswith("LUT_3D_SIZE"):
            n = int(l.split()[1])
        elif l and (l[0].isdigit() or l[0] in "-."):
            filas.append([float(x) for x in l.split()[:3]])
    a = np.array(filas, np.float32).reshape(n, n, n, 3)   # índice [b][g][r]
    return a


def aplicar_cube(c, lut):
    n = lut.shape[0]
    x = np.clip(c, 0, 1) * (n - 1)
    i0 = np.floor(x).astype(int); i1 = np.minimum(i0 + 1, n - 1); f = x - i0
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]; r1, g1, b1 = i1[..., 0], i1[..., 1], i1[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    L = lambda b, g, r: lut[b, g, r]
    c00 = L(b0, g0, r0) * (1 - fr) + L(b0, g0, r1) * fr
    c01 = L(b0, g1, r0) * (1 - fr) + L(b0, g1, r1) * fr
    c10 = L(b1, g0, r0) * (1 - fr) + L(b1, g0, r1) * fr
    c11 = L(b1, g1, r0) * (1 - fr) + L(b1, g1, r1) * fr
    c0 = c00 * (1 - fg) + c01 * fg; c1 = c10 * (1 - fg) + c11 * fg
    return c0 * (1 - fb) + c1 * fb


def _luma(c):
    return (c * np.array([0.2126, 0.7152, 0.0722], np.float32)).sum(-1, keepdims=True)


def procesar(c, g, auto=None):
    """c: (...,3) en 0..1. g: dict del grado. auto: valores calculados (ganancias, niveles)."""
    c = c.astype(np.float32).copy()
    if auto:
        if "ganancia" in auto: c = c * np.array(auto["ganancia"], np.float32)
        if "niveles" in auto:
            lo, hi = auto["niveles"]; c = (c - lo) / max(hi - lo, 1e-3)
        if "offset" in auto: c = c + np.array(auto["offset"], np.float32)
    c = np.clip(c, 0, 1)
    lin = c ** 2.2
    ev = float(g.get("exposicion", 0)); lin = lin * (2 ** ev)
    t = float(g.get("temperatura", 0)) / 100.0; ti = float(g.get("tinte", 0)) / 100.0
    lin = lin * np.array([1 + 0.12 * t, 1 - 0.10 * ti, 1 - 0.12 * t], np.float32)
    c = np.clip(lin, 0, None) ** (1 / 2.2)
    lift = np.array(g.get("lift", [0, 0, 0]), np.float32); gain = np.array(g.get("gain", [1, 1, 1]), np.float32)
    gam = np.array(g.get("gamma", [1, 1, 1]), np.float32)
    c = gain * (c + lift * (1 - c)); c = np.clip(c, 0, None) ** (1 / np.maximum(gam, 0.05))
    k = float(g.get("contraste", 1.0)); pv = float(g.get("pivote", 0.435))
    if k != 1.0:
        c = pv + (c - pv) * k
    s = float(g.get("saturacion", 1.0)); vib = float(g.get("vibrancia", 0.0))
    l = _luma(c)
    if vib:
        sat_actual = np.clip(c.max(-1, keepdims=True) - c.min(-1, keepdims=True), 0, 1)
        s = s * (1 + vib * (1 - sat_actual))
    c = l + (c - l) * s
    c = np.clip(c, 0, 1)
    if g.get("lut"):
        lut = leer_cube(g["lut"]); m = float(g.get("mezcla", 1.0))
        c = c * (1 - m) + aplicar_cube(c, lut) * m
    return np.clip(c, 0, 1)


def calcular_auto(g, archivo, ini, dur):
    modo = str(g.get("auto", "")); a = {}
    if not modo and not g.get("igualar"):
        return a
    px = muestras(archivo, ini, dur)
    if "balance" in modo:   # mundo gris suave sobre los tonos medios (no toca piel ni ojos de forma fuerte)
        l = _luma(px)[:, 0]; m = (l > 0.15) & (l < 0.85)
        med = px[m].mean(0) if m.sum() > 50 else px.mean(0)
        gan = np.clip(med.mean() / np.maximum(med, 1e-3), 0.85, 1.18)
        a["ganancia"] = (1 + (gan - 1) * 0.7).tolist()
    if "normalizar" in modo:
        l = _luma(px)[:, 0]; lo, hi = np.percentile(l, 0.5), np.percentile(l, 99.5)
        a["niveles"] = [float(min(lo, 0.08) * 0.8), float(max(hi, 0.85) + (1 - max(hi, 0.85)) * 0.2)]
    if g.get("igualar"):
        ref = muestras(g["igualar"], float(g.get("igualar_ini", 0.0)), float(g.get("igualar_dur", 3.0)))
        sm, ss = px.mean(0), px.std(0) + 1e-3; rm, rs = ref.mean(0), ref.std(0) + 1e-3
        gan = np.clip(rs / ss, 0.7, 1.4); a["ganancia"] = gan.tolist(); a["offset"] = np.clip(rm - sm * gan, -0.15, 0.15).tolist()
    return a


def lut_de_grado(g, archivo=None, ini=0.0, dur=None, cache="/tmp/megamotor-luts"):
    """Escribe el LUT del grado y devuelve su ruta (o None si el grado no cambia nada)."""
    if not g:
        return None
    auto = calcular_auto(g, archivo, ini, dur) if archivo else {}
    clave = hashlib.md5(json.dumps([g, auto], sort_keys=True, default=str).encode()).hexdigest()[:12]
    ruta = pathlib.Path(cache) / f"g-{clave}.cube"
    if ruta.exists():
        return str(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    x = np.linspace(0, 1, N, dtype=np.float32)
    b, gg, r = np.meshgrid(x, x, x, indexing="ij")
    rgb = np.stack([r, gg, b], -1)
    out = procesar(rgb, g, auto).reshape(-1, 3)
    with open(ruta, "w") as f:
        f.write(f"LUT_3D_SIZE {N}\n"); f.writelines(f"{a:.5f} {b_:.5f} {c:.5f}\n" for a, b_, c in out)
    return str(ruta)
