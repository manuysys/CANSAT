"""Print world bounds and contents for each top-level assembly group."""
import bpy
from mathutils import Vector

GLB = r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\export\cansat.glb"
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

root = next(o for o in bpy.data.objects if o.parent is None)
print("root:", root.name, "children:", len(root.children))

def mesh_descendants(o):
    out = []
    if o.type == 'MESH':
        out.append(o)
    for c in o.children:
        out.extend(mesh_descendants(c))
    return out

def world_bounds(objs):
    pts = []
    for o in objs:
        if o.type == 'MESH':
            pts.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
    if not pts:
        return None
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx

for i, g in enumerate(root.children):
    ms = mesh_descendants(g)
    b = world_bounds(ms)
    if b is None:
        continue
    mn, mx = b
    c = (mn + mx) / 2
    print(f"\n[{i:02d}] {g.name!r} meshes={len(ms)} verts={sum(len(o.data.vertices) for o in ms)}")
    print("  bounds min", tuple(round(v, 3) for v in mn), "max", tuple(round(v, 3) for v in mx))
    print("  center", tuple(round(v, 3) for v in c), "dims", tuple(round(v, 3) for v in (mx-mn)))
    print("  children:", [c.name for c in g.children][:20])
    # largest descendants
    for o in sorted(ms, key=lambda x: len(x.data.vertices), reverse=True)[:4]:
        print("    ", o.name, len(o.data.vertices))
