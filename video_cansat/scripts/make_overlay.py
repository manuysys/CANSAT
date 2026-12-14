"""Generate transparent 1920x1080 title / chapter overlays for the CanSat film."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import math

W, H = 1920, 1080
FPS = 30
FRAME_END = 1200
OUT = Path(r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\renders\overlays")
OUT.mkdir(parents=True, exist_ok=True)

FONT_DIR = Path(r"C:\Windows\Fonts")
F_HEAD = FONT_DIR / "bahnschrift.ttf"
F_BOLD = FONT_DIR / "seguisb.ttf"
F_BODY = FONT_DIR / "segoeui.ttf"
F_MONO = FONT_DIR / "consola.ttf"

GREEN = (61, 220, 132)
AMBER = (255, 176, 32)
BLUE = (63, 143, 209)
WHITE = (230, 238, 247)
MUTED = (139, 154, 171)
INK = (7, 12, 20)


def font(path, size):
    return ImageFont.truetype(str(path), size)


def smooth(v):
    v = max(0.0, min(1.0, v))
    return v * v * (3 - 2 * v)


def vis(frame, start, end, fade_in=15, fade_out=15):
    if frame < start or frame > end:
        return 0.0
    a = min(1.0, (frame - start) / fade_in if fade_in else 1.0)
    b = min(1.0, (end - frame) / fade_out if fade_out else 1.0)
    return smooth(min(a, b))


def rgba(color, alpha):
    return (*color, max(0, min(255, int(round(alpha * 255)))))


def text(draw, xy, s, f, color, alpha, anchor=None, shadow=True):
    if alpha <= 0.001:
        return
    x, y = xy
    if shadow:
        draw.text((x + 2, y + 2), s, font=f, fill=rgba((0, 0, 0), alpha * 0.55), anchor=anchor)
    draw.text((x, y), s, font=f, fill=rgba(color, alpha), anchor=anchor)


def wrap(draw, s, f, max_width):
    words = s.split()
    lines, cur = [], ""
    for word in words:
        cand = (cur + " " + word).strip()
        if draw.textbbox((0, 0), cand, font=f)[2] <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


CHAPTERS = [
    dict(start=60, end=225, idx="01", title="CARCASA EXTERIOR",
         kicker="PROTECCIÓN · VOLUMEN DE VUELO",
         body="Recubrimiento y cuerpo del CanSat. Protegen la electrónica y definen la geometría del vuelo.",
         accent=GREEN),
    dict(start=270, end=420, idx="02", title="ESTRUCTURA INTERNA",
         kicker="MAMPAROS · SOPORTES",
         body="Los mamparos y soportes ordenan los módulos y mantienen fija la carga útil.",
         accent=AMBER),
    dict(start=420, end=615, idx="03", title="ELECTRÓNICA DE VUELO",
         kicker="COMUNICACIONES · NAVEGACIÓN",
         body="Heltec TX, antena, GPS, IMU y placa de distribución JST para los sensores.",
         accent=BLUE),
    dict(start=615, end=780, idx="04", title="CÓMPUTO Y CÁMARA",
         kicker="ADQUISICIÓN · PROCESAMIENTO",
         body="Raspberry Pi Zero W y cámara AI: el núcleo de cómputo de la misión.",
         accent=GREEN),
    dict(start=780, end=930, idx="05", title="ENERGÍA",
         kicker="ALIMENTACIÓN · AUTONOMÍA",
         body="Batería 18650, step-up y control de encendido de la Raspberry.",
         accent=AMBER),
]

TITLE_F = font(F_HEAD, 84)
TITLE_SUB = font(F_BODY, 28)
INTRO_KICKER = font(F_MONO, 15)
TOP = font(F_MONO, 14)
TOP_SUB = font(F_MONO, 10)
CARD_IDX = font(F_MONO, 13)
CARD_KICKER = font(F_MONO, 11)
CARD_TITLE = font(F_HEAD, 42)
CARD_BODY = font(F_BODY, 22)
CARD_SIDE = font(F_MONO, 11)
OUTRO_TITLE = font(F_HEAD, 78)
OUTRO_SUB = font(F_BODY, 26)


def draw_top(draw, frame):
    a = 0.80
    draw.ellipse((84, 54, 92, 62), fill=rgba(GREEN, a))
    text(draw, (104, 47), "LA BASE CANSAT", TOP, WHITE, a, shadow=False)
    text(draw, (104, 68), "DESPIECE TÉCNICO", TOP_SUB, MUTED, a * 0.9, shadow=False)
    text(draw, (1836, 50), "MODELO 3D · SOLID EDGE", TOP, MUTED, a * 0.75, anchor="ra", shadow=False)
    text(draw, (1836, 1020), "LA BASE CANSAT · 2026", TOP_SUB, MUTED, 0.55, anchor="ra", shadow=False)


def draw_intro(draw, frame):
    a = vis(frame, 0, 64, 18, 16)
    if a <= 0:
        return
    x, y = 96, 292
    text(draw, (x, y), "MISIÓN DE MUESTREO", INTRO_KICKER, GREEN, a, shadow=False)
    text(draw, (x, y + 28), "LA BASE CANSAT", TITLE_F, WHITE, a)
    text(draw, (x, y + 120), "Despiece técnico", TITLE_SUB, MUTED, a)
    draw.line((x, y + 176, x + 500, y + 176), fill=rgba(GREEN, a * 0.75), width=2)
    text(draw, (x, y + 196), "Una lectura de su arquitectura interna.", font(F_BODY, 19), MUTED, a * 0.9, shadow=False)


def draw_chapter(draw, frame):
    card = next((c for c in CHAPTERS if c["start"] <= frame <= c["end"]), None)
    if card is None:
        return
    a = vis(frame, card["start"], card["end"], 14, 14)
    if a <= 0:
        return
    x0, y0, x1, y1 = 76, 790, 900, 1010
    draw.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=rgba(INK, a * 0.82))
    draw.rectangle((x0, y0, x0 + 4, y1), fill=rgba(card["accent"], a))
    text(draw, (x0 + 28, y0 + 18), f'{card["idx"]} / 05', CARD_IDX, card["accent"], a, shadow=False)
    text(draw, (x1 - 28, y0 + 18), card["kicker"], CARD_SIDE, MUTED, a * 0.75, anchor="ra", shadow=False)
    text(draw, (x0 + 28, y0 + 42), card["title"], CARD_TITLE, WHITE, a)
    lines = wrap(draw, card["body"], CARD_BODY, x1 - x0 - 56)
    yy = y0 + 104
    for line in lines[:3]:
        text(draw, (x0 + 28, yy), line, CARD_BODY, MUTED, a * 0.95, shadow=False)
        yy += 28


def draw_final(draw, frame):
    a = vis(frame, 930, 1080, 12, 20)
    if a > 0:
        # Reassembly marker, small and unobtrusive.
        x, y = 96, 900
        text(draw, (x, y), "MONTAJE FINAL", font(F_MONO, 14), GREEN, a, shadow=False)
        text(draw, (x, y + 26), "Los módulos vuelven a su posición.", font(F_BODY, 21), MUTED, a * 0.9, shadow=False)

    b = vis(frame, 1082, FRAME_END, 16, 0)
    if b <= 0:
        return
    x, y = 96, 352
    text(draw, (x, y), "SISTEMA DE MUESTREO", INTRO_KICKER, GREEN, b, shadow=False)
    text(draw, (x, y + 32), "LA BASE CANSAT", OUTRO_TITLE, WHITE, b)
    text(draw, (x, y + 124), "Arquitectura de vuelo · 2026", OUTRO_SUB, MUTED, b * 0.92, shadow=False)
    draw.line((x, y + 174, x + 390, y + 174), fill=rgba(GREEN, b * 0.7), width=2)


def make_frame(frame):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    draw_top(d, frame)
    draw_intro(d, frame)
    draw_chapter(d, frame)
    draw_final(d, frame)
    # Vignette/letterbox is applied in the 3D render, not here.
    return img


for frame in range(FRAME_END + 1):
    make_frame(frame).save(OUT / f"o_{frame:04d}.png", optimize=True)
    if frame % 120 == 0:
        print("OVERLAY", frame)

print("OVERLAY_DONE", FRAME_END + 1)
