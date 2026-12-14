import bpy
from mathutils import Vector
bpy.ops.wm.open_mainfile(filepath=r'C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\cansat_scene.blend')
bpy.context.scene.frame_set(0)
root=next(o for o in bpy.data.objects if o.parent is None)
def bbox(g):
    ms=[o for o in [g]+list(g.children_recursive) if o.type=='MESH']
    pts=[o.matrix_world @ Vector(c) for o in ms for c in o.bound_box]
    mn=Vector((min(p.x for p in pts),min(p.y for p in pts),min(p.z for p in pts)))
    mx=Vector((max(p.x for p in pts),max(p.y for p in pts),max(p.z for p in pts)))
    return tuple(round(v,4) for v in ((mn+mx)/2)), tuple(round(v,4) for v in (mx-mn))
for g in root.children:
    print(g.name, bbox(g))
