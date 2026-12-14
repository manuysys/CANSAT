"""Quick lookdev/preview: normalize the CanSat and render four views."""
import bpy
import math
import os
from mathutils import Vector

GLB = r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\export\cansat.glb"
OUT = r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\renders"
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

root = next(o for o in bpy.data.objects if o.parent is None)
root.rotation_mode = 'XYZ'
root.rotation_euler[0] = math.radians(90)
root.scale = (0.001, 0.001, 0.001)
bpy.context.view_layer.update()

def mesh_world_bounds(objs):
    pts = []
    for o in objs:
        if o.type == 'MESH' and not o.hide_render:
            pts.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx

meshes = [o for o in bpy.data.objects if o.type == 'MESH']
mn, mx = mesh_world_bounds(meshes)
center = (mn + mx) / 2
root.location.x -= center.x
root.location.y -= center.y
root.location.z -= mn.z
# leave a tiny clearance over the floor
root.location.z += 0.002
bpy.context.view_layer.update()
mn, mx = mesh_world_bounds(meshes)
print("NORMALIZED BOUNDS", tuple(round(v, 4) for v in mn), tuple(round(v, 4) for v in mx))
print("DIMS", tuple(round(v, 4) for v in (mx - mn)))

scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.render.resolution_x = 900
scene.render.resolution_y = 900
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.film_transparent = False
scene.render.image_settings.color_mode = 'RGBA'
scene.view_settings.look = 'AgX - Medium High Contrast'
try:
    scene.eevee.taa_render_samples = 32
except Exception:
    pass

# World
world = bpy.data.worlds.new("World") if not bpy.data.worlds else bpy.data.worlds[0]
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
bg.inputs["Color"].default_value = (0.006, 0.012, 0.024, 1)
bg.inputs["Strength"].default_value = 0.45

# Floor
bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
floor = bpy.context.object
floor.name = "Studio Floor"
fm = bpy.data.materials.new("Floor dark")
fm.use_nodes = True
fm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.012, 0.018, 0.028, 1)
fm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.34
fm.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.0
floor.data.materials.append(fm)

# Lights
def add_area(name, loc, energy, size, color):
    data = bpy.data.lights.new(name, 'AREA')
    data.energy = energy
    data.shape = 'DISK'
    data.size = size
    data.color = color
    ob = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    direction = Vector((0, 0, 0.11)) - ob.location
    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    return ob

add_area("Key", (-0.55, -0.65, 0.85), 180, 0.65, (1.0, 0.93, 0.84))
add_area("Fill", (0.55, -0.20, 0.40), 80, 0.75, (0.55, 0.72, 1.0))
add_area("Rim", (0.05, 0.70, 0.55), 220, 0.45, (0.35, 1.0, 0.65))
add_area("Top", (0.0, 0.0, 0.95), 50, 0.4, (0.8, 0.9, 1.0))

# Camera
cam_data = bpy.data.cameras.new("Camera")
cam = bpy.data.objects.new("Camera", cam_data)
bpy.context.collection.objects.link(cam)
scene.camera = cam
cam.data.lens = 55
cam.data.sensor_width = 36
target = Vector((0, 0, 0.105))

def place_cam(az_deg, elev_deg, radius):
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    loc = Vector((radius * math.cos(el) * math.sin(az),
                  -radius * math.cos(el) * math.cos(az),
                  target.z + radius * math.sin(el)))
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat('-Z', 'Y').to_euler()

# Improve imported basic materials: keep colors but give them a consistent PBR response.
for mat in bpy.data.materials:
    if not mat.use_nodes:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        try:
            bsdf.inputs["Roughness"].default_value = max(0.32, bsdf.inputs["Roughness"].default_value)
            bsdf.inputs["Metallic"].default_value = min(0.35, bsdf.inputs["Metallic"].default_value)
        except Exception:
            pass

def render(name, hide=(), az=-32, elev=16, radius=0.70):
    for o in meshes:
        o.hide_render = o.name in hide
    place_cam(az, elev, radius)
    scene.render.filepath = os.path.join(OUT, name + ".png")
    bpy.ops.render.render(write_still=True)
    print("RENDERED", scene.render.filepath)

render("preview_all", (), -32, 16, 0.70)
render("preview_no_cover", ("d1-mesh-0",), -32, 16, 0.70)
render("preview_no_shell", ("d1-mesh-0", "d0-mesh-0"), -32, 16, 0.70)
render("preview_cover_only", ("d0-mesh-0",), -32, 16, 0.70)
render("preview_other_side", (), 145, 14, 0.72)
