"""Render one 1080p still for final look checking.

Usage: blender -b scene.blend --python render_still.py -- 430 out.png 1920 1080 16
"""
import bpy
import os
import sys

argv = sys.argv
args = argv[argv.index('--') + 1:] if '--' in argv else []
frame = int(args[0]) if args else 430
out = args[1] if len(args) > 1 else r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\renders\still_1080.png"
resx = int(args[2]) if len(args) > 2 else 1920
resy = int(args[3]) if len(args) > 3 else 1080
samples = int(args[4]) if len(args) > 4 else 16

scene = bpy.context.scene
scene.frame_set(frame)
scene.render.resolution_x = resx
scene.render.resolution_y = resy
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.render.filepath = out
try:
    scene.eevee.taa_render_samples = samples
except Exception:
    pass
print("STILL", frame, resx, resy, samples, out)
bpy.ops.render.render(write_still=True)
print("STILL_DONE", out)
