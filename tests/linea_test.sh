#!/usr/bin/env bash
# Prueba de la línea de tiempo sin modelos: 2 pistas, texto, foto con rotación, disolver, color, música con ducking.
set -euo pipefail
cd "$(dirname "$0")/.."; export PYTHONPATH="$PWD/engine"; T=$(mktemp -d)
ffmpeg -y -v error -f lavfi -i testsrc2=s=1920x1080:r=30:d=8 -f lavfi -i "sine=f=220:d=8" -shortest -c:v libx264 -c:a aac "$T/cam.mp4"
ffmpeg -y -v error -f lavfi -i testsrc=s=600x400:d=1 -frames:v 1 "$T/foto.png"
ffmpeg -y -v error -f lavfi -i "sine=f=440:d=10" -c:a libmp3lame "$T/m.mp3"
cat > "$T/p.json" <<'J'
{"formato":{"ancho":1080,"alto":1920,"fps":30},"medios":{"cam":"cam.mp4","foto":"foto.png","m":"m.mp3"},
 "pistas_video":[[{"medio":"cam","entrada":0,"salida":4,"en":0,"color_grado":{"auto":"balance","temperatura":10},"escala":[[1,1],[1.5,1.12]]},
                  {"medio":"cam","entrada":4,"salida":8,"en":4,"transicion":{"entra":{"tipo":"disolver","dur":0.5}}}],
                 [{"medio":"foto","en":1,"dur":3,"ancho":500,"rotacion":[[0,-5],[3,5]],"transicion":{"entra":{"tipo":"deslizar_izq","dur":0.4}}},
                  {"tipo":"texto","texto":"Prueba","en":0.2,"dur":2,"y":1500,"tam":100,"borde":5}]],
 "pistas_audio":[{"nombre":"musica","volumen":-12,"duck":"voz","clips":[{"medio":"m","en":0,"salida":8}]}],
 "salida":{"archivo":"out.mp4"}}
J
python3 -m megamotor linea render "$T/p.json" > "$T/r.json"
python3 - "$T/r.json" <<'P'
import json,sys; r=json.load(open(sys.argv[1])); q=r["revision"]
assert abs(q["duracion"]-8)<0.15, q; assert not q["tramos_negros"], q; assert -17 < q["lufs"] < -11, q
print("OK linea:", r["segundos_render"], "s", q["avisos"])
P
echo "LINEA OK"
