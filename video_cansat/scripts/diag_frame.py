import bpy
from mathutils import Vector
bpy.ops.wm.open_mainfile(filepath=r'C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\cansat_scene.blend')
scene=bpy.context.scene
scene.frame_set(175)
cam=bpy.data.objects.get('Camera')
print('CAM', tuple(round(v,4) for v in cam.location))
print('CAMWORLD', tuple(round(v,4) for v in cam.matrix_world.translation))
for name in ('Recubrimiento CanSat:1','CanSat arriba:1','CanSat Mamparo:1','Heltec_V3:1'):
    ob=bpy.data.objects.get(name)
    if not ob:
        print('MISSING', name); continue
    ms=[o for o in [ob]+list(ob.children_recursive) if o.type=='MESH']
    pts=[]
    for o in ms:
        pts.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
    mn=Vector((min(p.x for p in pts),min(p.y for p in pts),min(p.z for p in pts)))
    mx=Vector((max(p.x for p in pts),max(p.y for p in pts),max(p.z for p in pts)))
    print(name, 'loc', tuple(round(v,4) for v in ob.location), 'bounds', tuple(round(v,4) for v in mn), tuple(round(v,4) for v in mx), 'hide', [o.hide_render for o in ms][:3])
