"""Revisión automática antes de entregar: negros, congelados, volumen (LUFS), pico, duración y hoja de fotogramas."""
import json, pathlib, re, subprocess


def revisar(video, hoja=True):
    v = pathlib.Path(video)
    p = subprocess.run(["ffmpeg", "-v", "info", "-i", str(v), "-vf", "blackdetect=d=0.4:pix_th=0.08,freezedetect=n=-55dB:d=1.5",
                        "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    e = p.stderr
    negros = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", e)]
    cong = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", e)]
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", e); TP = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", e)
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(v)], capture_output=True, text=True).stdout.strip()
    r = {"duracion": round(float(d or 0), 2), "lufs": float(I[-1]) if I else None, "pico_dbfs": float(TP[-1]) if TP else None,
         "tramos_negros": negros, "congelados_desde": cong}
    avisos = []
    if negros: avisos.append(f"{len(negros)} tramo(s) en negro")
    if cong: avisos.append(f"{len(cong)} tramo(s) congelado(s)")
    if r["lufs"] is not None and not (-16 <= r["lufs"] <= -12): avisos.append(f"volumen {r['lufs']} LUFS (meta -14)")
    if r["pico_dbfs"] is not None and r["pico_dbfs"] > -0.5: avisos.append(f"pico {r['pico_dbfs']} dBFS")
    r["avisos"] = avisos or ["ok"]
    if hoja:
        dur = float(d or 1); n = 12
        out = v.with_name(v.stem + "-hoja.jpg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-vf", f"fps={n / dur:.5f},scale=270:-2,tile=6x2",
                        "-frames:v", "1", str(out)])
        r["hoja"] = str(out)
    return r
