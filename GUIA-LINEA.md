# Línea de tiempo del Megamotor — editar por código como en Premiere y DaVinci

Un proyecto es un archivo `.json`. La IA (Claude) lo escribe o lo corrige, y el motor lo convierte en **un solo** comando de ffmpeg. Todo es gratis y corre en 2–4 CPU sin GPU.

```bash
export PYTHONPATH=engine
python3 -m megamotor linea auto video.mp4 --musica m.mp3 --gancho "Texto" --subs es --render   # la IA edita sola
python3 -m megamotor linea render proyecto.json [--borrador]                                    # renderiza (borrador = rápido, mitad de tamaño)
python3 -m megamotor linea montaje fotos/*.jpg --musica m.mp3 --golpes 2 --dur 15               # cortes al ritmo
python3 -m megamotor linea palabras video.mp4 -o palabras.json                                  # cada palabra con su segundo
python3 -m megamotor linea ritmo musica.mp3 | escenas video.mp4 | revisar salida.mp4
```
Modelos (una vez por sesión): `bash ".../herramientas/nivel-motionconia/instalar-nivel.sh" --transcribir` y `pip install "sherpa-onnx==1.12.40" soundfile numpy`.

## Qué equivale a qué
| Premiere / DaVinci | Megamotor |
|---|---|
| Pistas V1, V2… y A1, A2… | `pistas_video` (la 1 abajo) y `pistas_audio` |
| Recortar clip, velocidad, rampas | `entrada`, `salida`, `en`, `velocidad` |
| Movimiento, escala, rotación, opacidad con fotogramas clave | `x`, `y`, `escala`, `rotacion` = número o `[[t, valor, curva]]`; `opacidad` |
| Curvas de velocidad (ease) | `lineal`, `suave`, `entrada`, `salida` |
| Reencuadre automático (Auto Reframe / Smart Reframe) | `seguir`: `[[t, x]]`; lo calcula `ia.seguir_persona` |
| Disolver, deslizar | `transicion.entra/sale`: `disolver`, `aparecer`, `deslizar_izq/der/arriba/abajo` (el clip anterior queda debajo) |
| Texto / títulos | clip `"tipo": "texto"` con `fuente`, `tam`, `borde`, `sombra`, `caja` |
| Página Color: balance, exposición, lift/gamma/gain, LUT | `color_grado`: `exposicion`, `contraste`, `saturacion`, `vibrancia`, `temperatura`, `tinte`, `lift`, `gamma`, `gain`, `lut`+`mezcla`, `auto: "balance+normalizar"` |
| Igualar planos (Shot Match) | `color_grado.igualar: "otro.mp4"` |
| Efectos: desenfoque, nitidez, viñeta, grano, B/N, croma, estabilizar | `efectos: [{"tipo": "grano", "fuerza": 1}]`; `ff` = cualquier filtro de ffmpeg |
| Fairlight: limpiar, EQ de voz, compresor, ducking, -14 LUFS | `procesos: ["limpiar","voz"]`, `duck: "voz"`, `master.lufs` |
| Subtítulos karaoke | `subtitulos_ass` (los hace `--subs es`) |
| Exportar | `salida.archivo`, `crf`, `preset`; revisión automática al terminar |

## Ejemplo mínimo
```json
{"formato": {"ancho": 1080, "alto": 1920, "fps": 30},
 "medios": {"cam": "toma.mp4", "musica": "m.mp3"},
 "pistas_video": [[
   {"medio": "cam", "entrada": 2, "salida": 14, "en": 0, "color_grado": {"auto": "balance", "saturacion": 1.06},
    "escala": [[3, 1.0, "lineal"], [3.04, 1.12, "lineal"]]}
 ], [
   {"tipo": "texto", "texto": "Gancho", "en": 0.2, "dur": 2.5, "y": 420, "tam": 96, "caja": "black@0.55",
    "transicion": {"entra": {"tipo": "aparecer", "dur": 0.35}}}
 ]],
 "pistas_audio": [{"nombre": "voz", "procesos": ["limpiar", "voz"], "clips": []},
                  {"nombre": "musica", "volumen": -14, "duck": "voz", "clips": [{"medio": "musica", "en": 0, "salida": 12}]}],
 "master": {"lufs": -14}, "salida": {"archivo": "reel.mp4"}}
```
El audio de un clip de video va solo a la pista `voz` (cámbialo con `"audio": "otra"` o apágalo con `"audio": false`). Los tiempos de los fotogramas clave son relativos al inicio del clip.

## Reglas de Emmanuel que el motor respeta
- Sus videos no se acortan: `auto` no corta pausas ni muletillas salvo con `--cortar`.
- Se mueve el elemento, no la pantalla entera, en motion graphics (las transiciones deslizan el clip).
- Música solo si el original no trae; efectos y música por debajo de la voz (ducking).
- Render por debajo de 10 minutos y revisión automática (negros, congelados, volumen, hoja de fotogramas) antes de entregar.

## Medido el 20 dic 2026 (4 CPU, sin GPU)
- Proyecto de 19 s con 2 pistas, foto rotando, texto, disolver, LUT, punch-in, música con ducking: 30 s de render.
- Edición automática de 19 s (transcripción, seguimiento, punch-ins, subtítulos, música): 30 s de render.
- Montaje de 8 s al ritmo (117,5 BPM detectados): 11 s de render.
