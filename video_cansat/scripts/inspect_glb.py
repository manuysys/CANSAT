"""Read-only diagnostic: import the exported CanSat GLB and print its structure."""
import bpy
import os
from mathutils import Vector

GLB = r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\export\cansat.glb"

# Clean factory scene.
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

objects = list(bpy.data.objects)
meshes = [o for o in objects if o.type == 'MESH']
empties = [o for o in objects if o.type == 'EMPTY']

def bounds(objs):
    pts = []
    for o in objs:
        if o.type == 'MESH':
            pts.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
    if not pts:
        return None
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx, mx - mn

print("=== SUMMARY ===")
print("objects:", len(objects), "meshes:", len(meshes), "empties:", len(empties))
print("materials:", len(bpy.data.materials))
b = bounds(meshes)
print("bounds min:", tuple(round(v, 4) for v in b[0]))
print("bounds max:", tuple(round(v, 4) for v in b[1]))
print("dimensions:", tuple(round(v, 4) for v in b[2]))

print("\n=== ROOTS ===")
for o in objects:
    if o.parent is None:
        print(o.type, repr(o.name), "loc", tuple(round(v, 4) for v in o.location), "scale", tuple(round(v, 4) for v in o.scale))

print("\n=== MESHES (first 180) ===")
for o in sorted(meshes, key=lambda x: x.name.lower())[:180]:
    parent = o.parent.name if o.parent else '-'
    print(f"{o.name!r}\tverts={len(o.data.vertices)}\tparent={parent!r}\tmat={[m.name for m in o.data.materials if m]}")

print("\n=== TOP-LEVEL HIERARCHY ===")
def walk(o, depth=0, limit=4):
    if depth > limit:
        return
    indent = "  " * depth
    print(f"{indent}{o.type} {o.name!r} children={len(o.children)}")
    for c in o.children:
        walk(c, depth + 1, limit)

for o in objects:
    if o.parent is None:
        walk(o, 0, 3)

print("\n=== MATERIAL NAMES (first 120) ===")
for m in list(bpy.data.materials)[:120]:
    print(repr(m.name))
