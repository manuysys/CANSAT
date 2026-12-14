"""Compose a one-page AI analysis report for the external aerial photo."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import json

ROOT = Path(r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT")
OUT = ROOT / "presentacion_cansat" / "analisis_ia"
DET35 = OUT / "deteccion_conf_035.jpg"
DET20 = OUT / "deteccion_conf_020.jpg"
PIPE = ROOT / "cansat_seg_poc" / "outputs" / "analisis_imagen_externa" / "vis" / "IMAGEN_ANALISIS_IA_evid.jpg"
JSON_IN = OUT / "deteccion.json"

W, H = 1920, 1080
F = Path(r"C:\Windows\Fonts")
F_HEAD = F / "bahnschrift.ttf"
F_BOLD = F / "seguisb.ttf"
F_BODY = F / "segoeui.ttf"
F_MONO = F / "consola.ttf"

WHITE = (235, 242, 250)
MUTED = (143, 158, 174)
GREEN = (61, 220, 132)
AMBER = (255, 176, 32)
BLUE = (80, 166, 235)
INK = (7, 12, 20)


def font(p, s):
    return ImageFont.truetype(str(p), s)


def text(d, xy, s, f, color=WHITE, anchor=None):
    d.text(xy, s, font=f, fill=color, anchor=anchor)


def wrap(d, s, f, width):
    words = s.split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if d.textbbox((0, 0), cand, font=f)[2] <= width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


canvas = Image.new("RGB", (W, H), INK)
d = ImageDraw.Draw(canvas)
# Main annotated image (the version with 0.35 confidence is cleaner).
main = Image.open(DET35).convert("RGB")
main.thumbnail((1200, 900), Image.LANCZOS)
x0, y0 = 42, 100
canvas.paste(main, (x0, y0))
# thin frame
d.rectangle((x0 - 1, y0 - 1, x0 + main.width, y0 + main.height), outline=(40, 55, 72), width=1)

# Header
d.rectangle((0, 0, W, 76), fill=(5, 9, 15))
d.ellipse((42, 30, 50, 38), fill=GREEN)
text(d, (62, 20), "ANÁLISIS IA · IMAGEN AÉREA EXTERNA", font(F_HEAD, 28), WHITE)
text(d, (62, 51), "Frame de otro grupo · prueba del pipeline local, no telemetría de la misión", font(F_BODY, 16), MUTED)
text(d, (W - 42, 28), "La Base Cansat", font(F_MONO, 14), GREEN, anchor="ra")
text(d, (W - 42, 51), "modelo YOLOv8n VisDrone · 1280 px", font(F_MONO, 11), MUTED, anchor="ra")

px, py = 1280, 100
panel_w = W - px - 42
d.rounded_rectangle((px, py, px + panel_w, 1010), radius=14, fill=(12, 19, 30), outline=(30, 43, 58))

def section(draw, y, title):
    text(draw, (px + 24, y), title, font(F_MONO, 12), GREEN)
    draw.line((px + 24, y + 22, px + panel_w - 24, y + 22), fill=(35, 52, 70), width=1)
    return y + 38

y = section(d, 124, "RESULTADOS DE DETECCIÓN")
text(d, (px + 24, y), "conf 0.20", font(F_MONO, 13), MUTED)
text(d, (px + panel_w - 24, y), "2 personas · 7 vehículos", font(F_BOLD, 18), WHITE, anchor="ra")
y += 34
text(d, (px + 24, y), "conf 0.35", font(F_MONO, 13), MUTED)
text(d, (px + panel_w - 24, y), "0 personas · 6 vehículos", font(F_BOLD, 18), WHITE, anchor="ra")
y += 38
text(d, (px + 24, y), "Las dos personas de 0.20 desaparecen a 0.35.", font(F_BODY, 14), AMBER)
y += 23
text(d, (px + 24, y), "Revisar a mano: pueden ser falsos positivos.", font(F_BODY, 14), MUTED)

y = section(d, 304, "PARÁMETROS DEL ANÁLISIS")
params = [
    ("Detector", "yolov8n_visdrone.pt"),
    ("Umbrales", "conf 0.20 / 0.35 · NMS 1280"),
    ("Terreno", "cansat_seg_terrain_v2 · 320 px"),
    ("Daño", "damage3 + two-stage ep6"),
    ("Color", "gray-world / color-norm"),
    ("OOD", "sí · fuera de distribución"),
]
for k, v in params:
    text(d, (px + 24, y), k, font(F_MONO, 11), MUTED)
    text(d, (px + panel_w - 24, y), v, font(F_BODY, 13), WHITE, anchor="ra")
    y += 26

y = section(d, 500, "LECTURA DEL PIPELINE")
text(d, (px + 24, y), "terreno dominante", font(F_MONO, 11), MUTED)
text(d, (px + panel_w - 24, y), "building 52.4 % · bare 45.5 %", font(F_BODY, 13), WHITE, anchor="ra")
y += 27
text(d, (px + 24, y), "daño / incendio", font(F_MONO, 11), MUTED)
text(d, (px + panel_w - 24, y), "32.3 % · flag INCENDIO", font(F_BODY, 13), AMBER, anchor="ra")
y += 27
text(d, (px + 24, y), "estrés ambiental", font(F_MONO, 11), MUTED)
text(d, (px + panel_w - 24, y), "USI 524 · bruma 98 %", font(F_BODY, 13), WHITE, anchor="ra")
y += 34
note = ("El clasificador marca OOD y bruma densa. La segmentación y el "
        "diagnóstico de incendio NO son confiables en esta imagen; la detección "
        "de vehículos es la salida más utilizable.")
for line in wrap(d, note, font(F_BODY, 14), panel_w - 48):
    text(d, (px + 24, y), line, font(F_BODY, 14), MUTED)
    y += 20

y = section(d, 750, "ARCHIVOS")
text(d, (px + 24, y), "deteccion_conf_020.jpg", font(F_MONO, 10), BLUE)
text(d, (px + panel_w - 24, y), "2 pers. · 7 veh.", font(F_MONO, 10), MUTED, anchor="ra")
y += 20
text(d, (px + 24, y), "deteccion_conf_035.jpg", font(F_MONO, 10), BLUE)
text(d, (px + panel_w - 24, y), "0 pers. · 6 veh.", font(F_MONO, 10), MUTED, anchor="ra")
y += 20
text(d, (px + 24, y), "segmentacion_pipeline.jpg", font(F_MONO, 10), BLUE)
text(d, (px + panel_w - 24, y), "máscara + diagnóstico", font(F_MONO, 10), MUTED, anchor="ra")
y += 20
text(d, (px + 24, y), "deteccion.json", font(F_MONO, 10), BLUE)
text(d, (px + panel_w - 24, y), "cajas y parámetros", font(F_MONO, 10), MUTED, anchor="ra")

# Footer
d.line((42, 1038, W - 42, 1038), fill=(30, 43, 58), width=1)
text(d, (42, 1050), "Fuente: IMAGEN_ANALISIS_IA.jpeg · análisis local con los modelos del proyecto · no es una captura de la misión", font(F_BODY, 13), MUTED)
text(d, (W - 42, 1050), "2026", font(F_MONO, 12), MUTED, anchor="ra")

canvas.save(OUT / "reporte_ia.png")
print("WROTE", OUT / "reporte_ia.png")
