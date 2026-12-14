"""Build two telemetry figures from the two observed packet anchors.

`telemetria_observada.png` only shows the two observed packets.
`telemetria_escenario_prueba.png` adds an explicitly marked, unmeasured
interpolation for rehearsal. Neither figure claims that the intermediate
samples were measured.
"""
from pathlib import Path
import csv
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import Rectangle

ROOT = Path(r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT")
OUT = ROOT / "presentacion_cansat" / "telemetria"
OUT.mkdir(parents=True, exist_ok=True)
FONTS = Path(r"C:\Windows\Fonts")

# The packet index is the only temporal axis available; packet 9 is the first
# reported packet and packet 91 the last.
packets = np.array([9.0, 91.0])
data = {
    "Altitud": (np.array([693.2, 738.0]), "m", "#7dd3fc", 1),
    "Presión": (np.array([932.7, 927.7]), "hPa", "#a78bfa", 1),
    "Temperatura": (np.array([30.7, 32.9]), "°C", "#fbbf24", 1),
    "Humedad": (np.array([42.0, 35.0]), "%", "#34d399", 1),
    "RSSI": (np.array([-33.0, -97.0]), "dBm", "#ff6b78", 1),
    "SNR": (np.array([11.0, 6.0]), "dB", "#ffb020", 1),
}

BG = "#0b0e14"
CARD = "#10161f"
GRID = "#263241"
TXT = "#dbe4ee"
MUT = "#8b9aab"

try:
    f_head = fm.FontProperties(fname=str(FONTS / "bahnschrift.ttf"))
    f_body = fm.FontProperties(fname=str(FONTS / "segoeui.ttf"))
    f_mono = fm.FontProperties(fname=str(FONTS / "consola.ttf"))
except Exception:
    f_head = f_body = f_mono = None


def style_ax(ax, label, unit, color, values):
    ax.set_facecolor(CARD)
    ax.grid(True, color=GRID, alpha=0.55, linewidth=0.7)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.tick_params(colors=MUT, labelsize=8)
    ax.set_xlim(0, 100)
    lo, hi = float(values.min()), float(values.max())
    pad = max(0.08 * (hi - lo), 0.8 if unit != "dBm" else 3.0)
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlabel("paquete", color=MUT, fontsize=8, fontproperties=f_mono)
    ax.set_title(label, loc="left", color=TXT, fontsize=12, fontproperties=f_head, pad=8)
    ax.text(1, 1.02, unit, transform=ax.transAxes, ha="right", va="bottom",
            color=MUT, fontsize=8, fontproperties=f_mono)


def draw_observed():
    fig, axes = plt.subplots(2, 3, figsize=(16, 9), facecolor=BG)
    fig.subplots_adjust(left=0.055, right=0.97, top=0.80, bottom=0.10, hspace=0.53, wspace=0.24)
    fig.text(0.055, 0.925, "LA BASE CANSAT", color="#3ddc84", fontsize=10, fontproperties=f_mono)
    fig.text(0.055, 0.875, "Telemetría · dos paquetes observados", color=TXT, fontsize=24, fontproperties=f_head)
    fig.text(0.055, 0.837, "Inicio pkt 9 y fin pkt 91. No hay muestras intermedias: la línea punteada sólo une los valores observados.",
             color=MUT, fontsize=10.5, fontproperties=f_body)
    fig.text(0.97, 0.925, "VALORES OBSERVADOS", color="#3ddc84", fontsize=9, fontproperties=f_mono, ha="right")
    fig.text(0.97, 0.875, "sin interpolación", color=MUT, fontsize=9, fontproperties=f_mono, ha="right")

    for ax, (label, (vals, unit, color, _dec)) in zip(axes.ravel(), data.items()):
        style_ax(ax, label, unit, color, vals)
        ax.plot(packets, vals, color=color, lw=1.4, linestyle=(0, (4, 3)), alpha=0.9)
        ax.scatter(packets, vals, s=38, color=color, edgecolor=BG, linewidth=1.5, zorder=3)
        for i, (p, v) in enumerate(zip(packets, vals)):
            ha = "left" if i == 0 else "right"
            ax.annotate(f"{v:.1f} {unit}", (p, v), xytext=(9 if i == 0 else -9, 9),
                        textcoords="offset points", ha=ha, color=TXT, fontsize=10,
                        fontproperties=f_mono)
        delta = vals[1] - vals[0]
        sign = "+" if delta >= 0 else ""
        fig.text(ax.get_position().x0, ax.get_position().y0 - 0.048,
                 f"Δ {sign}{delta:.1f} {unit}", color=color, fontsize=9, fontproperties=f_mono)

    fig.text(0.055, 0.035, "Datos de telemetría aportados para la presentación; no se inventaron muestras intermedias.",
             color=MUT, fontsize=8.5, fontproperties=f_body)
    fig.text(0.97, 0.035, "pkt 9 → 91 · 82 paquetes", color=MUT, fontsize=8.5,
             fontproperties=f_mono, ha="right")
    fig.savefig(OUT / "telemetria_observada.png", dpi=120, facecolor=BG)
    plt.close(fig)
    print("WROTE", OUT / "telemetria_observada.png")


def draw_demo():
    # Smooth, purely visual interpolation between the two anchors. It is
    # explicitly marked as a rehearsal scenario, never as measured data.
    x = np.linspace(9, 91, 280)
    u = (x - 9) / 82
    ease = u * u * (3 - 2 * u)
    fig, axes = plt.subplots(2, 3, figsize=(16, 9), facecolor=BG)
    fig.subplots_adjust(left=0.055, right=0.97, top=0.75, bottom=0.10, hspace=0.53, wspace=0.24)
    # amber warning band, impossible to miss
    fig.patches.append(Rectangle((0, 0.863), 1, 0.137, transform=fig.transFigure,
                                 facecolor="#291b06", edgecolor="#ffb020", linewidth=0))
    fig.text(0.055, 0.945, "ESCENARIO DE PRUEBA · VALORES INTERMEDIOS NO MEDIDOS",
             color="#ffb020", fontsize=14, fontproperties=f_head)
    fig.text(0.055, 0.900, "La Base Cansat · telemetría ilustrativa para ensayo de presentación",
             color=TXT, fontsize=12, fontproperties=f_body)
    fig.text(0.97, 0.945, "NO USAR COMO REGISTRO REAL", color="#ff6b78", fontsize=9,
             fontproperties=f_mono, ha="right")

    for ax, (label, (vals, unit, color, _dec)) in zip(axes.ravel(), data.items()):
        style_ax(ax, label, unit, color, vals)
        curve = vals[0] + (vals[1] - vals[0]) * ease
        ax.plot(x, curve, color=color, lw=1.6, alpha=0.9)
        ax.scatter(packets, vals, s=42, color=color, edgecolor=BG, linewidth=1.5, zorder=3)
        ax.annotate(f"{vals[0]:.1f} {unit}", (9, vals[0]), xytext=(8, 8),
                    textcoords="offset points", color=TXT, fontsize=9,
                    fontproperties=f_mono, ha="left", va="bottom")
        ax.annotate(f"{vals[1]:.1f} {unit}", (91, vals[1]), xytext=(-8, 8),
                    textcoords="offset points", color=TXT, fontsize=9,
                    fontproperties=f_mono, ha="right", va="bottom")


    fig.text(0.055, 0.035, "Sólo los valores de pkt 9 y pkt 91 son observados. El resto de la curva es una interpolación de prueba.",
             color=MUT, fontsize=8.5, fontproperties=f_body)
    fig.text(0.97, 0.035, "no es telemetría registrada", color="#ffb020", fontsize=8.5,
             fontproperties=f_mono, ha="right")
    fig.savefig(OUT / "telemetria_escenario_prueba.png", dpi=120, facecolor=BG)
    plt.close(fig)
    print("WROTE", OUT / "telemetria_escenario_prueba.png")


# CSV with only the two observed rows.
with (OUT / "telemetria_paquetes.csv").open("w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["paquete", "altitud_m", "presion_hpa", "temperatura_c", "humedad_pct", "rssi_dbm", "snr_db"])
    w.writerow([9, 693.2, 932.7, 30.7, 42.0, -33.0, 11.0])
    w.writerow([91, 738.0, 927.7, 32.9, 35.0, -97.0, 6.0])
print("WROTE", OUT / "telemetria_paquetes.csv")

draw_observed()
draw_demo()
