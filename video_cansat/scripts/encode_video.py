"""Composite the rendered 3D frames with the title overlays and encode the MP4."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat")
FRAMES = ROOT / "renders" / "final" / "f_%04d.png"
OVERLAYS = ROOT / "renders" / "overlays" / "o_%04d.png"
OUT = ROOT / "output" / "la_base_cansat_despiece_1080p.mp4"
OUT.parent.mkdir(parents=True, exist_ok=True)

if not list((ROOT / "renders" / "final").glob("f_*.png")):
    raise SystemExit("No hay frames 3D en renders/final")
if not list((ROOT / "renders" / "overlays").glob("o_*.png")):
    raise SystemExit("No hay overlays en renders/overlays")

cmd = [
    "ffmpeg", "-y",
    "-framerate", "30", "-i", str(FRAMES),
    "-framerate", "30", "-i", str(OVERLAYS),
    "-filter_complex",
    "[0:v]fade=t=in:st=0:d=0.5,fade=t=out:st=39.2:d=0.8[v0];"
    "[1:v]scale=1920:1080[ov];"
    "[v0][ov]overlay=0:0:format=auto,format=yuv420p[v]",
    "-map", "[v]",
    "-c:v", "libx264", "-preset", "slow", "-crf", "18",
    "-movflags", "+faststart",
    str(OUT),
]
print(" ".join(cmd))
subprocess.run(cmd, check=True)
print("OUTPUT", OUT)
print("SIZE", OUT.stat().st_size)
