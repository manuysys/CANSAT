"""Render the saved CanSat scene as a PNG sequence.

Usage:
    blender -b video_cansat/cansat_scene.blend --python video_cansat/scripts/render_animation.py -- OUTDIR 640 360 8
"""
import bpy
import os
import sys

argv = sys.argv
args = argv[argv.index('--') + 1:] if '--' in argv else []
outdir = args[0] if args else r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\renders\frames"
resx = int(args[1]) if len(args) > 1 else 1920
resy = int(args[2]) if len(args) > 2 else 1080
samples = int(args[3]) if len(args) > 3 else 16
start = int(args[4]) if len(args) > 4 else 0
end = int(args[5]) if len(args) > 5 else 960

os.makedirs(outdir, exist_ok=True)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.render.resolution_x = resx
scene.render.resolution_y = resy
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.render.fps = 30
scene.frame_start = start
scene.frame_end = end
scene.render.filepath = os.path.join(outdir, "f_")
try:
    scene.eevee.taa_render_samples = samples
except Exception:
    pass

print(f"RENDERING {resx}x{resy} samples={samples} -> {outdir}")
bpy.ops.render.render(animation=True)
print("RENDER_DONE")
