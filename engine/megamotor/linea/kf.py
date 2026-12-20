"""Fotogramas clave → expresión de ffmpeg (variable t = segundos de la línea de tiempo).
Un valor puede ser un número fijo o una lista [[t, v, curva], ...]. Curvas: lineal, suave, entrada, salida."""

CURVAS = {
    "lineal": "({p})",
    "suave": "if(lt({p},0.5),4*pow({p},3),1-pow(-2*{p}+2,3)/2)",   # cúbica de entrada y salida (tipo After Effects)
    "entrada": "pow({p},3)",
    "salida": "(1-pow(1-{p},3))",
}


def es_animado(v):
    return isinstance(v, list) and len(v) > 0 and isinstance(v[0], (list, tuple))


def expr(v, var="t"):
    if not es_animado(v):
        return f"{float(v):.5f}"
    pts = sorted(([float(k[0]), float(k[1]), (k[2] if len(k) > 2 else "suave")] for k in v), key=lambda k: k[0])
    if len(pts) == 1:
        return f"{pts[0][1]:.5f}"
    out = f"{pts[-1][1]:.5f}"
    for (t0, v0, c), (t1, v1, _) in reversed(list(zip(pts, pts[1:]))):
        d = max(t1 - t0, 1e-4)
        p = f"clip(({var}-{t0:.4f})/{d:.4f},0,1)"
        seg = f"({v0:.5f}+({v1 - v0:.5f})*{CURVAS.get(c, CURVAS['suave']).format(p=p)})"
        out = f"if(lt({var},{t1:.4f}),{seg},{out})"
    return f"if(lt({var},{pts[0][0]:.4f}),{pts[0][1]:.5f},{out})"


def maximo(v):
    return max(k[1] for k in v) if es_animado(v) else float(v)


def desplazar(v, dt):
    """Pasa tiempos relativos al clip a tiempo de la línea."""
    return [[k[0] + dt, *k[1:]] for k in v] if es_animado(v) else v
