"""Diagnostic renders for the lower bulkhead / internal stack."""
import bpy
import math
import os
from mathutils import Vector

ROOT = r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT"
BLEND = os.path.join(ROOT, "video_cansat", "cansat_scene.blend")
OUT = os.path.join(ROOT, "video_cansat", "renders", "bulkhead")
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath=BLEND)
scene = bpy.context.scene
scene.frame_set(0)

# Hide overlays/ground for a clean diagnostic.
for name in ("Display platform", "Platform ring", "Studio floor"):
    ob = bpy.data.objects.get(name)
    if ob:
        ob.hide_render = True

root = next(o for o in bpy.data.objects if o.parent is None)
children = list(root.children)

COLORS = {
    "Recubrimiento CanSat": (0.8, 0.8, 0.8, 1),
    "CanSat arriba": (0.18, 0.20, 0.24, 1),
    "CanSat Mamparo": (0.1, 0.7, 0.9, 1),
    "mamparoCámara": (1.0, 0.1, 0.8, 1),
    "arandela": (0.9, 0.9, 0.1, 1),
    "Heltec_V3": (0.1, 0.9, 0.3, 1),
    "Antena": (0.9, 0.4, 0.1, 1),
    "NEO-6M": (0.1, 0.3, 1.0, 1),
    "MPU6050 Accelerometer": (0.8, 0.1, 0.1, 1),
    "P280": (0.5, 0.1, 0.8, 1),
    "Raspberry Pi Zero 2 W": (0.1, 0.9, 0.9, 1),
    "BATERIA18650": (0.2, 0.5, 1.0, 1),
    "XT30 macho": (1.0, 0.6, 0.1, 1),
    "Soporte Batería CanSat": (0.9, 0.8, 0.2, 1),
    "Soporte GPS:1": (0.6, 0.9, 0.4, 1),
    "Soporte GPS:2": (0.6, 0.9, 0.4, 1),
    "Soporte raspberry": (0.9, 0.9, 0.4, 1),
}

for g in children:
    c = (0.5, 0.5, 0.5, 1)
    for prefix, col in COLORS.items():
        if g.name.startswith(prefix):
            c = col
            break
    for o in [g] + list(g.children_recursive):
        o.color = c

# Workbench, per-object colours.
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.studio_light = 'paint.sl'
scene.display.shading.color_type = 'OBJECT'
scene.display.shading.show_shadows = True
scene.display.shading.show_cavity = True
scene.display.shading.cavity_type = 'BOTH'
scene.display.shading.curvature_ridge_factor = 1.4
scene.display.shading.curvature_valley_factor = 1.2
scene.render.resolution_x = 800
scene.render.resolution_y = 900
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.film_transparent = False

cam = bpy.data.objects.get("Camera")
target = bpy.data.objects.get("Camera target")


def look_at(az_deg, elev_deg, radius, tz=0.08, tx=0.0):
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    t = Vector((tx, 0, tz))
    loc = t + Vector((radius * math.cos(el) * math.sin(az),
                      -radius * math.cos(el) * math.cos(az),
                      radius * math.sin(el)))
    target.location = t
    cam.location = loc


def set_visible(group_prefixes):
    for g in children:
        visible = any(g.name.startswith(p) for p in group_prefixes)
        for o in [g] + list(g.children_recursive):
            o.hide_render = not visible


def render(name, prefixes, az=-30, elev=10, radius=0.38, tz=0.08, tx=0.0):
    set_visible(prefixes)
    look_at(az, elev, radius, tz, tx)
    scene.render.filepath = os.path.join(OUT, name + ".png")
    bpy.ops.render.render(write_still=True)
    print("RENDERED", scene.render.filepath)


# Full internals, cover removed.
render("internals_front", ("CanSat arriba", "CanSat Mamparo", "mamparoCámara", "arandela",
                           "Heltec_V3", "Antena", "NEO-6M", "MPU6050 Accelerometer", "P280",
                           "Raspberry Pi Zero 2 W", "BATERIA18650", "XT30 macho",
                           "Soporte Batería CanSat", "Soporte GPS:1", "Soporte GPS:2",
                           "Soporte raspberry"), az=-28, elev=8, radius=0.38)
render("internals_side", ("CanSat arriba", "CanSat Mamparo", "mamparoCámara", "arandela",
                          "Heltec_V3", "Antena", "NEO-6M", "MPU6050 Accelerometer", "P280",
                          "Raspberry Pi Zero 2 W", "BATERIA18650", "XT30 macho",
                          "Soporte Batería CanSat", "Soporte GPS:1", "Soporte GPS:2",
                          "Soporte raspberry"), az=70, elev=8, radius=0.38)
render("bulkheads_only", ("CanSat Mamparo", "mamparoCámara"), az=-30, elev=6, radius=0.30)
render("camera_bulkhead_alone", ("mamparoCámara",), az=-25, elev=12, radius=0.24, tz=0.02)
render("top_bulkhead_alone", ("CanSat Mamparo",), az=-25, elev=12, radius=0.24, tz=0.14)

print("DONE")
