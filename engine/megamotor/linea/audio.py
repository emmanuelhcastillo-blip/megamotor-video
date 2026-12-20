"""Audio tipo Fairlight: cadenas por pista y master. Todo son filtros de ffmpeg (gratis).
Procesos de pista: limpiar (rnnoise), voz (paso alto, presencia, de-esser, compresor), compresor, eq_grave, eq_brillo.
Ducking: una pista con "duck": "voz" baja sola cuando suena la voz (sidechain)."""
import os, pathlib

RNNOISE = [os.environ.get("MEGAMOTOR_RNNOISE", ""),
           "/mnt/project-files/Motion Graphics de Emmanuel/herramientas/nivel-motionconia/limpiar-voz/voz-limpia.rnnn"]


def _rnn():
    for r in RNNOISE:
        if r and pathlib.Path(r).exists():
            return r
    return None


def cadena_pista(procesos):
    f = []
    for p in procesos or []:
        if p == "limpiar":
            r = _rnn(); f.append(f"arnndn=m='{r}'" if r else "afftdn=nf=-25")
        elif p == "voz":
            f += ["highpass=f=80", "equalizer=f=250:t=q:w=1:g=-2", "equalizer=f=3500:t=q:w=1.2:g=2.5",
                  "deesser=i=0.4", "acompressor=threshold=0.09:ratio=3:attack=8:release=120:makeup=1.6"]
        elif p == "compresor":
            f.append("acompressor=threshold=0.12:ratio=2.5:attack=15:release=200:makeup=1.3")
        elif p == "eq_grave":
            f.append("equalizer=f=90:t=q:w=0.8:g=3")
        elif p == "eq_brillo":
            f.append("equalizer=f=9000:t=q:w=0.8:g=2.5")
        elif p.startswith("af:"):          # filtro de ffmpeg tal cual, para casos especiales
            f.append(p[3:])
    return f


def tempo(v):
    """atempo solo acepta 0.5–2: se encadena."""
    f = []
    while v > 2.0:
        f.append("atempo=2.0"); v /= 2.0
    while v < 0.5:
        f.append("atempo=0.5"); v /= 0.5
    if abs(v - 1) > 1e-3:
        f.append(f"atempo={v:.4f}")
    return f


def master(lufs=-14, pico=-1.0):
    return [f"alimiter=limit={10 ** (pico / 20):.3f}:level=disabled",
            f"loudnorm=I={lufs}:TP={pico}:LRA=11", "aresample=48000"]
