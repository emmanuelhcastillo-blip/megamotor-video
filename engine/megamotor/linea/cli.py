"""python -m megamotor linea <comando>"""
import argparse, json, pathlib, sys


def main(argv):
    ap = argparse.ArgumentParser(prog="megamotor linea", description="Línea de tiempo: edición por código tipo Premiere/DaVinci")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("render", help="renderizar un proyecto .json"); s.add_argument("proyecto"); s.add_argument("-o"); s.add_argument("--borrador", action="store_true")
    s = sub.add_parser("auto", help="la IA edita a una persona hablando y escribe el proyecto")
    s.add_argument("video"); s.add_argument("--musica"); s.add_argument("--gancho"); s.add_argument("--cortar", action="store_true",
        help="quitar pausas y muletillas (apagado por defecto: sus videos no se acortan)")
    s.add_argument("--subs", choices=["no", "es", "es-pt"], default="no"); s.add_argument("--lut"); s.add_argument("-o", default="proyecto.json")
    s.add_argument("--render", action="store_true", help="renderizar al terminar")
    s = sub.add_parser("montaje", help="fotos/videos cortados al ritmo de la música"); s.add_argument("medios", nargs="+")
    s.add_argument("--musica", required=True); s.add_argument("--golpes", type=int, default=2); s.add_argument("--inicio", type=float, default=0)
    s.add_argument("--dur", type=float); s.add_argument("-o", default="montaje.json")
    s = sub.add_parser("palabras", help="transcribir con el momento de cada palabra"); s.add_argument("video"); s.add_argument("-o")
    s = sub.add_parser("ritmo", help="tempo y golpes de una música"); s.add_argument("musica")
    s = sub.add_parser("escenas", help="cortes de cámara de un video"); s.add_argument("video"); s.add_argument("--umbral", type=float, default=0.3)
    s = sub.add_parser("revisar", help="negros, congelados, volumen y hoja de fotogramas"); s.add_argument("video")
    a = ap.parse_args(argv)
    from . import ia, compilar, qc
    if a.cmd == "render":
        print(json.dumps(compilar.render(a.proyecto, a.o, a.borrador), indent=1, ensure_ascii=False))
    elif a.cmd == "auto":
        out = pathlib.Path(a.o).resolve(); ws = ia.palabras(a.video)
        (out.parent / (out.stem + "-palabras.json")).write_text(json.dumps(ws, ensure_ascii=False), encoding="utf-8")
        sub_ass = None
        if a.subs != "no":
            from .. import captions
            ass = captions.build_ass([{"word": w["w"], "start": w["ini"], "end": w["fin"]} for w in ws], None)
            sub_ass = out.parent / (out.stem + ".ass"); sub_ass.write_text(ass, encoding="utf-8")
        P = ia.reel_hablado(pathlib.Path(a.video).resolve(), ws, a.musica and pathlib.Path(a.musica).resolve(), a.gancho, a.cortar, sub_ass, a.lut,
                            salida=out.stem + ".mp4")
        out.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8"); print("proyecto:", out)
        if a.render: print(json.dumps(compilar.render(out), indent=1, ensure_ascii=False))
    elif a.cmd == "montaje":
        out = pathlib.Path(a.o).resolve()
        P = ia.montaje_ritmo([str(pathlib.Path(m).resolve()) for m in a.medios], pathlib.Path(a.musica).resolve(), a.golpes, out.stem + ".mp4", a.inicio, a.dur)
        out.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8"); print("proyecto:", out, P["_ritmo"])
    elif a.cmd == "palabras":
        ws = ia.palabras(a.video); t = json.dumps(ws, ensure_ascii=False)
        (pathlib.Path(a.o).write_text(t, encoding="utf-8") if a.o else print(t))
    elif a.cmd == "ritmo":
        r = ia.ritmo(a.musica); print(json.dumps({"bpm": r["bpm"], "golpes": len(r["golpes"]), "primeros": r["golpes"][:16], "fuertes": r["fuertes"][:16]}))
    elif a.cmd == "escenas":
        print(json.dumps(ia.escenas(a.video, a.umbral)))
    elif a.cmd == "revisar":
        print(json.dumps(qc.revisar(a.video), indent=1, ensure_ascii=False))
