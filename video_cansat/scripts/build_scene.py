"""Build the editable CanSat exploded-view scene.

The geometry comes from the GLB exported by the Solid Edge viewer. This script
normalizes the CAD assembly, assigns a clean studio look, groups the top-level
parts into chapters, creates the camera/light rig and writes the animation.

Run:
    blender -b --python video_cansat/scripts/build_scene.py
"""
import bpy
import math
import os
from mathutils import Matrix, Vector

ROOT = r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT"
GLB = os.path.join(ROOT, "video_cansat", "export", "cansat.glb")
OUT = os.path.join(ROOT, "video_cansat")
BLEND = os.path.join(OUT, "cansat_scene.blend")
STILLS = os.path.join(OUT, "renders")

FPS = 30
FRAME_END = 1200  # 40 seconds

# Low-resolution stills for iteration. Change these two values for the final pass.
PREVIEW_RES = (960, 540)
PREVIEW_SAMPLES = 24

os.makedirs(STILLS, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

root = next(o for o in bpy.data.objects if o.parent is None)
root.rotation_mode = 'XYZ'
root.rotation_euler[0] = math.radians(90)
root.scale = (0.001, 0.001, 0.001)
bpy.context.view_layer.update()


def all_meshes():
    return [o for o in bpy.data.objects if o.type == 'MESH']


def mesh_world_bounds(objs):
    pts = []
    for o in objs:
        if o.type == 'MESH':
            pts.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


meshes = all_meshes()
mn, mx = mesh_world_bounds(meshes)
center = (mn + mx) / 2
root.location.x -= center.x
root.location.y -= center.y
root.location.z -= mn.z
root.location.z += 0.002
bpy.context.view_layer.update()
mn, mx = mesh_world_bounds(meshes)
print("MODEL BOUNDS", tuple(round(v, 4) for v in mn), tuple(round(v, 4) for v in mx))
print("MODEL DIMS", tuple(round(v, 4) for v in (mx - mn)))

# --------------------------------------------------------------------------
# Scene / render
# --------------------------------------------------------------------------
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.render.resolution_x, scene.render.resolution_y = PREVIEW_RES
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.render.fps = FPS
scene.frame_start = 0
scene.frame_end = FRAME_END
scene.render.filepath = os.path.join(STILLS, "preview_")
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.view_settings.exposure = -0.35
try:
    scene.eevee.taa_render_samples = PREVIEW_SAMPLES
    scene.eevee.use_shadows = True
    scene.eevee.use_volumetric_shadows = False
except Exception:
    pass

world = bpy.data.worlds.new("Studio World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.003, 0.006, 0.013, 1)
bg.inputs["Strength"].default_value = 0.35

# --------------------------------------------------------------------------
# Materials
# --------------------------------------------------------------------------
def make_mat(name, color, metallic=0.0, roughness=0.45, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.18 if metallic > 0.2 else 0.0
        bsdf.inputs["Coat Roughness"].default_value = 0.18
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    mat.diffuse_color = (*color, 1)
    return mat

MAT_SHELL = make_mat("Shell / black anodized", (0.018, 0.022, 0.028), 0.68, 0.28)
MAT_FRAME = make_mat("Internal frame / graphite", (0.045, 0.052, 0.062), 0.58, 0.36)
MAT_STEEL = make_mat("Steel / mounts", (0.22, 0.25, 0.29), 0.72, 0.28)
MAT_ACCENT = make_mat("Mission amber", (0.84, 0.32, 0.045), 0.35, 0.28,
                      emission=(0.84, 0.22, 0.02), emission_strength=0.15)
MAT_RING = make_mat("Ring glow", (0.01, 0.05, 0.03), 0.2, 0.3,
                    emission=(0.12, 0.85, 0.42), emission_strength=0.55)

# Small extra components modelled from the real CanSat photos.
MAT_PCB_DARK = make_mat("PCB / dark", (0.010, 0.045, 0.028), 0.2, 0.38)
MAT_PCB_BLUE = make_mat("PCB / blue", (0.012, 0.055, 0.16), 0.25, 0.35)
MAT_PCB_GREEN = make_mat("PCB / green", (0.015, 0.16, 0.065), 0.2, 0.4)
MAT_COPPER = make_mat("Copper", (0.48, 0.19, 0.055), 0.85, 0.2)
MAT_GOLD = make_mat("Gold pads", (0.72, 0.48, 0.12), 0.9, 0.18)
MAT_WHITE_PLASTIC = make_mat("JST white", (0.62, 0.64, 0.62), 0.0, 0.5)
MAT_BLACK_PLASTIC = make_mat("Camera black", (0.006, 0.007, 0.009), 0.1, 0.34)
MAT_LENS = make_mat("Camera lens", (0.005, 0.01, 0.025), 0.6, 0.12)
MAT_ORANGE_RIBBON = make_mat("Camera ribbon", (0.52, 0.18, 0.025), 0.0, 0.55)
MAT_RED_WIRE = make_mat("Wire red", (0.55, 0.02, 0.015), 0.0, 0.45)
MAT_BLACK_WIRE = make_mat("Wire black", (0.008, 0.008, 0.008), 0.0, 0.45)
MAT_YELLOW_WIRE = make_mat("Wire yellow", (0.65, 0.45, 0.015), 0.0, 0.45)
MAT_BLUE_WIRE = make_mat("Wire blue", (0.02, 0.08, 0.45), 0.0, 0.45)

# Improve all imported materials slightly, preserving their RGB information.
for mat in bpy.data.materials:
    if mat in (MAT_SHELL, MAT_FRAME, MAT_STEEL, MAT_ACCENT, MAT_RING):
        continue
    if not mat.use_nodes:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if not bsdf:
        continue
    try:
        bsdf.inputs["Roughness"].default_value = max(0.34, bsdf.inputs["Roughness"].default_value)
        bsdf.inputs["Metallic"].default_value = min(0.30, bsdf.inputs["Metallic"].default_value)
    except Exception:
        pass

# --------------------------------------------------------------------------
# Top-level groups and chapters
# --------------------------------------------------------------------------
def child_startswith(prefix):
    return next(g for g in root.children if g.name.startswith(prefix))

GROUP_PREFIX = {
    "cover": "Recubrimiento CanSat",
    "body": "CanSat arriba",
    "top_bulkhead": "CanSat Mamparo",
    "camera_bulkhead": "mamparoCámara",
    "washer": "arandela",
    "heltec": "Heltec_V3",
    "antenna": "Antena",
    "gps": "NEO-6M",
    "imu": "MPU6050 Accelerometer",
    "p280": "P280",
    "pi": "Raspberry Pi Zero 2 W",
    "battery": "BATERIA18650",
    "xt30": "XT30 macho",
    "battery_mount": "Soporte Batería CanSat",
    "gps_mount_1": "Soporte GPS:1",
    "gps_mount_2": "Soporte GPS:2",
    "pi_mount": "Soporte raspberry",
}

groups = {k: child_startswith(v) for k, v in GROUP_PREFIX.items()}
for k, g in groups.items():
    g["cansat_key"] = k

# Assign custom materials to the visually dominant structural parts.
def replace_material(group, mat):
    for o in [group] + list(group.children_recursive):
        if o.type == 'MESH':
            o.data.materials.clear()
            o.data.materials.append(mat)

replace_material(groups["cover"], MAT_SHELL)
replace_material(groups["body"], MAT_FRAME)
replace_material(groups["top_bulkhead"], MAT_STEEL)
replace_material(groups["camera_bulkhead"], MAT_ACCENT)
replace_material(groups["washer"], MAT_STEEL)
for key in ("battery_mount", "gps_mount_1", "gps_mount_2", "pi_mount"):
    replace_material(groups[key], MAT_STEEL)

# The native camera bulkhead is saved rotated 90°: its plane runs across the
# tube instead of closing the bottom. Rotate it around its own centre and align
# it with the bottom of the body so it reads as a bulkhead in the video.
def world_bounds_of(group):
    return mesh_world_bounds([o for o in [group] + list(group.children_recursive) if o.type == 'MESH'])

body_min_z = world_bounds_of(groups["body"])[0].z
plate_min, plate_max = world_bounds_of(groups["camera_bulkhead"])
pivot = (plate_min + plate_max) / 2
fix = (Matrix.Translation(pivot)
       @ Matrix.Rotation(math.radians(-90), 4, 'X')
       @ Matrix.Translation(-pivot))
groups["camera_bulkhead"].matrix_world = fix @ groups["camera_bulkhead"].matrix_world
bpy.context.view_layer.update()
plate_min, plate_max = world_bounds_of(groups["camera_bulkhead"])
plate_thickness = plate_max.z - plate_min.z
# Put the top of the plate flush with the body bottom, leaving it visible as a
# thin bottom bulkhead instead of a vertical plate crossing the internals.
wanted_center_z = body_min_z - plate_thickness / 2
groups["camera_bulkhead"].matrix_world = (
    Matrix.Translation((0, 0, wanted_center_z - ((plate_min.z + plate_max.z) / 2)))
    @ groups["camera_bulkhead"].matrix_world
)
bpy.context.view_layer.update()

# Re-normalize after the bulkhead correction so the feet rest on the platform.
mn2, mx2 = mesh_world_bounds(all_meshes())
root.location.z += 0.002 - mn2.z
bpy.context.view_layer.update()
mn3, mx3 = mesh_world_bounds(all_meshes())
print("CAMERA BULKHEAD FIXED", tuple(round(v, 4) for v in (plate_min.z, plate_max.z)))
print("FINAL BOUNDS", tuple(round(v, 4) for v in mn3), tuple(round(v, 4) for v in mx3))

# --------------------------------------------------------------------------
# Extra boards / camera visible in the real CanSat photos.
# These are simplified representative boards: the original CAD assembly did
# not place them, so they are modelled with primitives and parented to the
# corresponding existing module.
# --------------------------------------------------------------------------
def add_box(parent, name, dims, local_loc, mat, rotation=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0))
    ob = bpy.context.object
    ob.name = name
    ob.scale = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.parent = parent
    ob.location = local_loc
    if rotation:
        ob.rotation_euler = rotation
    ob.data.materials.append(mat)
    return ob


def add_cylinder(parent, name, radius, depth, local_loc, mat, axis='Z', vertices=32):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=(0, 0, 0))
    ob = bpy.context.object
    ob.name = name
    if axis == 'Y':
        ob.rotation_euler[0] = math.radians(90)
    elif axis == 'X':
        ob.rotation_euler[1] = math.radians(90)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    ob.parent = parent
    ob.location = local_loc
    ob.data.materials.append(mat)
    return ob


def add_wire(parent, name, points, mat, radius=0.00045):
    curve = bpy.data.curves.new(name, 'CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = radius
    curve.bevel_resolution = 2
    sp = curve.splines.new('POLY')
    sp.points.add(len(points) - 1)
    for p, point in zip(sp.points, points):
        p.co = (*point, 1)
    ob = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(ob)
    ob.parent = parent
    ob.data.materials.append(mat)
    return ob


def make_anchor(name, parent, world_loc):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = 'PLAIN_AXES'
    bpy.context.collection.objects.link(e)
    e.parent = parent
    e.matrix_world = Matrix.Translation(world_loc)
    return e


def group_center(g):
    mn, mx = world_bounds_of(g)
    return (mn + mx) / 2, mn, mx

# AI camera on the top bulkhead.
top_center, top_min, top_max = group_center(groups["top_bulkhead"])
cam_anchor = make_anchor("AI camera mount", groups["top_bulkhead"],
                         (top_center.x, top_center.y, top_max.z + 0.004))
add_box(cam_anchor, "AI camera PCB", (0.026, 0.020, 0.0016), (0, 0, 0), MAT_PCB_GREEN)
add_box(cam_anchor, "AI camera stiffener", (0.021, 0.016, 0.0012), (0, 0, 0.0012), MAT_PCB_DARK)
add_cylinder(cam_anchor, "AI camera lens barrel", 0.0052, 0.006, (0, -0.001, 0.0056), MAT_BLACK_PLASTIC)
add_cylinder(cam_anchor, "AI camera lens glass", 0.0035, 0.001, (0, -0.001, 0.009), MAT_LENS)
add_box(cam_anchor, "AI camera connector", (0.006, 0.003, 0.002), (0.009, -0.007, 0.0015), MAT_WHITE_PLASTIC)
# Short orange ribbon tail, enough to read as the camera flex.
add_wire(cam_anchor, "AI camera flex", [(0.008, -0.009, 0.001), (0.012, -0.016, -0.012), (0.010, -0.022, -0.045)],
         MAT_ORANGE_RIBBON, radius=0.0008)

# JST distribution board just below the Heltec TX module.
heltec_center, heltec_min, heltec_max = group_center(groups["heltec"])
jst_anchor = make_anchor("TX JST distribution", groups["heltec"],
                         (heltec_center.x, heltec_center.y, heltec_min.z - 0.006))
add_box(jst_anchor, "JST carrier PCB", (0.034, 0.022, 0.0014), (0, 0, 0), MAT_PCB_DARK)
for i, x in enumerate((-0.012, -0.004, 0.004, 0.012)):
    add_box(jst_anchor, f"JST connector {i+1}", (0.005, 0.004, 0.0042), (x, -0.006, 0.0028), MAT_WHITE_PLASTIC)
for i, (x, mat) in enumerate(((-0.012, MAT_RED_WIRE), (-0.004, MAT_BLACK_WIRE),
                              (0.004, MAT_YELLOW_WIRE), (0.012, MAT_BLUE_WIRE))):
    add_wire(jst_anchor, f"JST wire {i+1}",
             [(x, -0.006, 0.001), (x * 1.4, -0.016, -0.018), (x * 1.8, -0.022, -0.055)],
             mat, radius=0.00045)
# Tiny header and pads on the carrier.
add_box(jst_anchor, "TX adapter header", (0.020, 0.004, 0.003), (0, 0.006, 0.0022), MAT_WHITE_PLASTIC)
add_box(jst_anchor, "TX adapter pad", (0.006, 0.004, 0.0005), (0, 0.003, 0.001), MAT_GOLD)

# Battery-side power boards: step-up and Raspberry power switch.
battery_center, battery_min, battery_max = group_center(groups["battery"])
step_anchor = make_anchor("Step-up converter", groups["battery"],
                          (battery_max.x + 0.010, battery_center.y - 0.002, battery_center.z + 0.006))
add_box(step_anchor, "Step-up PCB", (0.020, 0.014, 0.0014), (0, 0, 0), MAT_PCB_BLUE)
add_cylinder(step_anchor, "Step-up inductor", 0.0045, 0.006, (-0.004, 0.002, 0.0035), MAT_COPPER)
add_box(step_anchor, "Step-up IC", (0.004, 0.004, 0.0018), (0.004, 0.001, 0.002), MAT_BLACK_PLASTIC)
add_box(step_anchor, "Step-up capacitor", (0.003, 0.002, 0.0025), (0.008, -0.004, 0.0022), MAT_STEEL)
add_box(step_anchor, "Step-up terminal", (0.005, 0.003, 0.003), (-0.008, -0.005, 0.0022), MAT_WHITE_PLASTIC)

switch_anchor = make_anchor("Raspberry power switch", groups["battery"],
                            (battery_min.x - 0.012, battery_center.y + 0.002, battery_center.z - 0.002))
add_box(switch_anchor, "Power switch PCB", (0.014, 0.012, 0.0013), (0, 0, 0), MAT_PCB_DARK)
for i, (x, y) in enumerate(((-0.003, -0.002), (0.003, 0.002))):
    add_box(switch_anchor, f"Power switch IC {i+1}", (0.003, 0.003, 0.0016), (x, y, 0.0018), MAT_BLACK_PLASTIC)
add_box(switch_anchor, "Power switch JST", (0.005, 0.003, 0.0035), (0.004, -0.004, 0.0024), MAT_WHITE_PLASTIC)
add_box(switch_anchor, "Power switch pad", (0.004, 0.003, 0.0004), (-0.004, 0.003, 0.0008), MAT_GOLD)

# Small sensor lead dressing around the carrier.
add_wire(jst_anchor, "Sensor lead red", [(-0.012, -0.006, 0.001), (-0.020, -0.012, -0.025), (-0.024, -0.018, -0.050)],
         MAT_RED_WIRE, radius=0.0004)
add_wire(jst_anchor, "Sensor lead black", [(-0.004, -0.006, 0.001), (-0.012, -0.014, -0.028), (-0.018, -0.020, -0.052)],
         MAT_BLACK_WIRE, radius=0.0004)

# --------------------------------------------------------------------------
# Studio floor and platform
# --------------------------------------------------------------------------
bpy.ops.mesh.primitive_cylinder_add(vertices=160, radius=0.31, depth=0.012, location=(0, 0, -0.006))
platform = bpy.context.object
platform.name = "Display platform"
pm = make_mat("Platform", (0.008, 0.012, 0.018), 0.25, 0.28)
platform.data.materials.append(pm)

bpy.ops.mesh.primitive_torus_add(
    major_segments=192, minor_segments=8,
    major_radius=0.285, minor_radius=0.0012,
    location=(0, 0, 0.0015),
)
ring = bpy.context.object
ring.name = "Platform ring"
ring.data.materials.append(MAT_RING)

bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, -0.012))
floor = bpy.context.object
floor.name = "Studio floor"
floor.data.materials.append(make_mat("Floor", (0.003, 0.005, 0.009), 0.0, 0.38))

# --------------------------------------------------------------------------
# Lights
# --------------------------------------------------------------------------
def add_area(name, loc, energy, size, color):
    data = bpy.data.lights.new(name, 'AREA')
    data.energy = energy
    data.shape = 'DISK'
    data.size = size
    data.color = color
    ob = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector((0, 0, 0.10)) - ob.location).to_track_quat('-Z', 'Y').to_euler()
    return ob

add_area("Key softbox", (-0.55, -0.62, 0.78), 135, 0.62, (1.0, 0.91, 0.79))
add_area("Fill", (0.58, -0.20, 0.38), 55, 0.78, (0.48, 0.68, 1.0))
add_area("Rim", (0.02, 0.68, 0.56), 115, 0.42, (0.32, 0.72, 1.0))
add_area("Top", (0.0, 0.02, 0.95), 55, 0.40, (0.8, 0.9, 1.0))

# A subtle moving practical light for chapters. Its position is keyframed later.
practical_data = bpy.data.lights.new("Chapter glow", 'POINT')
practical_data.energy = 0.7
practical_data.color = (0.3, 1.0, 0.55)
practical_data.shadow_soft_size = 0.12
practical = bpy.data.objects.new("Chapter glow", practical_data)
bpy.context.collection.objects.link(practical)
practical.location = (-0.12, -0.05, 0.12)

# --------------------------------------------------------------------------
# Camera rig
# --------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("Camera")
cam = bpy.data.objects.new("Camera", cam_data)
bpy.context.collection.objects.link(cam)
scene.camera = cam
cam.data.lens = 55
cam.data.sensor_width = 36
cam.data.clip_start = 0.005
cam.data.clip_end = 50

target = bpy.data.objects.new("Camera target", None)
bpy.context.collection.objects.link(target)
constraint = cam.constraints.new('TRACK_TO')
constraint.target = target
constraint.track_axis = 'TRACK_NEGATIVE_Z'
constraint.up_axis = 'UP_Y'


def set_camera(frame, tx, ty, tz, az_deg, elev_deg, radius):
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    t = Vector((tx, ty, tz))
    loc = t + Vector((radius * math.cos(el) * math.sin(az),
                      -radius * math.cos(el) * math.cos(az),
                      radius * math.sin(el)))
    target.location = t
    cam.location = loc
    target.keyframe_insert("location", frame=frame)
    cam.keyframe_insert("location", frame=frame)

# --------------------------------------------------------------------------
# Animation helpers
# --------------------------------------------------------------------------
def offset_group(key, frame, offset_mm):
    g = groups[key]
    base = g.get("cansat_home")
    if base is None:
        base = g.location.copy()
        g["cansat_home"] = list(base)
    g.location = Vector(base) + Vector(offset_mm)
    g.keyframe_insert("location", frame=frame)


def hold_group(key, frame):
    offset_group(key, frame, (0, 0, 0))


# Home positions must be captured before any keyframes.
for g in groups.values():
    g["cansat_home"] = list(g.location)

# Initial state, held until the cover starts moving.
for key in groups:
    offset_group(key, 0, (0, 0, 0))
    offset_group(key, 68, (0, 0, 0))

# Carcasa exterior: the closed shell stays in frame through the whole chapter
# so it can be seen and described. It only opens after that card ends.
offset_group("cover", 225, (0, 0, 0))
offset_group("cover", 255, (72, 180, 0))
offset_group("cover", 270, (900, 900, 0))
offset_group("body", 435, (0, 0, 0))
offset_group("body", 450, (-900, 0, 0))

# Structure remains near the centre during its own chapter.
offset_group("top_bulkhead", 315, (0, 22, 0))
offset_group("camera_bulkhead", 330, (0, 0, 0))
offset_group("washer", 400, (-70, 50, 28))

# Only the modules of the active chapter move away from the central frame.
MODULE_OFFSETS = {
    "heltec": (-48, 6, 30),
    "antenna": (-58, 6, 26),
    "gps": (-68, 4, 44),
    "imu": (58, 4, 38),
    "p280": (64, 4, 34),
    "pi": (66, 4, 58),
    "battery": (-8, 4, 72),
    "xt30": (74, 4, 46),
    "battery_mount": (-8, 4, 66),
    "gps_mount_1": (-68, 4, 44),
    "gps_mount_2": (-68, 4, 44),
    "pi_mount": (66, 4, 58),
}
FLIGHT_KEYS = ("heltec", "antenna", "gps", "imu", "p280")
for i, key in enumerate(FLIGHT_KEYS):
    offset_group(key, 450 + i * 5, MODULE_OFFSETS[key])
for i, key in enumerate(("gps_mount_1", "gps_mount_2")):
    offset_group(key, 468 + i * 4, MODULE_OFFSETS[key])
for i, key in enumerate(("pi", "pi_mount")):
    offset_group(key, 650 + i * 5, MODULE_OFFSETS[key])
for i, key in enumerate(("battery", "battery_mount", "xt30")):
    offset_group(key, 800 + i * 5, MODULE_OFFSETS[key])

# Hold every group in its place until its own chapter. Without these keys the
# Bezier curves start drifting from frame 68 toward their final offsets, which
# is why parts were appearing outside the closed shell during the carcasa shot.
offset_group("top_bulkhead", 300, (0, 0, 0))
offset_group("washer", 385, (0, 0, 0))
for key in FLIGHT_KEYS:
    offset_group(key, 435, (0, 0, 0))
for key in ("gps_mount_1", "gps_mount_2"):
    offset_group(key, 450, (0, 0, 0))
for key in ("pi", "pi_mount"):
    offset_group(key, 635, (0, 0, 0))
for key in ("battery", "battery_mount", "xt30"):
    offset_group(key, 785, (0, 0, 0))

# Reassembly: modules return first, then structure, body and cover.
for i, key in enumerate(MODULE_OFFSETS):
    offset_group(key, 930 + i * 3, (0, 0, 0))
offset_group("top_bulkhead", 955, (0, 0, 0))
offset_group("camera_bulkhead", 960, (0, 0, 0))
offset_group("washer", 965, (0, 0, 0))
offset_group("body", 985, (0, 0, 0))
offset_group("cover", 1010, (0, 0, 0))

# Everything stays assembled at the end.
for key in groups:
    offset_group(key, 1080, (0, 0, 0))
    offset_group(key, FRAME_END, (0, 0, 0))

# --------------------------------------------------------------------------
# Camera choreography
# --------------------------------------------------------------------------
CAMERA_KEYS = [
    # frame, target x/y/z, azimuth, elevation, radius
    (0, 0.00, 0.00, 0.082, -28, 13, 0.58),      # assembled hero
    (55, 0.00, 0.00, 0.085, -21, 14, 0.55),     # slow orbit
    (70, 0.00, 0.00, 0.085, -28, 13, 0.58),     # carcasa chapter
    (140, 0.00, 0.00, 0.085, -28, 13, 0.56),    # close shell
    (200, 0.00, 0.00, 0.085, -28, 12, 0.57),    # hold shell
    (230, 0.00, 0.00, 0.090, -30, 16, 0.64),    # opening transition
    (270, 0.00, 0.00, 0.085, -18, 12, 0.55),    # structure
    (320, 0.00, 0.00, 0.095, -12, 12, 0.47),    # long structure zoom
    (390, 0.00, 0.00, 0.080, -20, 10, 0.52),    # hold
    (430, 0.00, 0.00, 0.080, -22, 9, 0.56),     # transition
    (455, -0.03, 0.00, 0.110, -26, 9, 0.38),    # electronics / JST zoom
    (520, -0.03, 0.00, 0.105, -18, 8, 0.40),    # hold electronics
    (575, -0.04, 0.00, 0.080, -24, 7, 0.43),    # GPS / IMU zoom
    (615, 0.00, 0.00, 0.075, -20, 7, 0.56),     # transition
    (650, 0.00, 0.00, 0.145, 18, 10, 0.29),     # AI camera zoom
    (700, 0.01, 0.00, 0.080, 26, 7, 0.34),      # Pi zoom
    (750, 0.00, 0.00, 0.070, 18, 6, 0.48),      # hold compute
    (785, 0.00, 0.00, 0.060, 6, 4, 0.36),       # energy zoom
    (850, 0.00, 0.00, 0.062, 2, 4, 0.38),       # hold energy
    (930, 0.00, 0.00, 0.070, -6, 6, 0.56),      # reassembly pullback
    (1000, 0.00, 0.00, 0.080, -18, 10, 0.56),
    (1080, 0.00, 0.00, 0.085, -24, 13, 0.52),
    (1140, 0.00, 0.00, 0.085, -18, 12, 0.48),
    (FRAME_END, 0.00, 0.00, 0.085, -22, 12, 0.50),
]
for key in CAMERA_KEYS:
    set_camera(*key)

# Practical light follows the chapter, subtly.
LIGHT_KEYS = [
    (0, (-0.22, -0.12, 0.14)),
    (200, (0.04, -0.08, 0.16)),
    (320, (-0.18, -0.08, 0.13)),
    (500, (-0.16, -0.10, 0.12)),
    (700, (0.14, -0.12, 0.10)),
    (850, (0.02, -0.18, 0.07)),
    (1000, (-0.05, -0.12, 0.12)),
    (FRAME_END, (-0.18, -0.10, 0.13)),
]
for f, pos in LIGHT_KEYS:
    practical.location = pos
    practical.keyframe_insert("location", frame=f)

# Smooth easing on all F-curves; linear on the platform is irrelevant here.
for ob in [*groups.values(), cam, target, practical]:
    if ob.animation_data and ob.animation_data.action:
        for fc in ob.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'AUTO_CLAMPED'
                kp.handle_right_type = 'AUTO_CLAMPED'

# Set a slight depth of field on the camera. The focus distance is updated by
# a driver-like per-key value via a focus empty parented to the target.
focus = bpy.data.objects.new("Focus point", None)
bpy.context.collection.objects.link(focus)
focus.parent = target
focus.location = (0, 0, 0)
cam.data.dof.use_dof = True
cam.data.dof.focus_object = focus
cam.data.dof.aperture_fstop = 8.0

# --------------------------------------------------------------------------
# Save + preview stills
# --------------------------------------------------------------------------
bpy.ops.wm.save_as_mainfile(filepath=BLEND)
print("SAVED", BLEND)

# Render a compact set of keyframes for look development.
PREVIEW_FRAMES = [0, 115, 175, 245, 335, 430, 505, 590, 660, 790, 855, 930]
for frame in PREVIEW_FRAMES:
    scene.frame_set(frame)
    scene.render.filepath = os.path.join(STILLS, f"key_{frame:04d}.png")
    bpy.ops.render.render(write_still=True)
    print("RENDERED", scene.render.filepath)

print("DONE")
