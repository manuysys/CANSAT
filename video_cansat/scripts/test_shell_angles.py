import bpy, math, os
from mathutils import Vector
bpy.ops.wm.open_mainfile(filepath=r'C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\cansat_scene.blend')
scene=bpy.context.scene
scene.frame_set(0)
# hide all except the outer cover
root=next(o for o in bpy.data.objects if o.type == 'EMPTY' and o.name.startswith('CanSat'))
cover=next(o for o in bpy.data.objects if o.name.startswith('Recubrimiento'))
for g in root.children:
    for o in [g]+list(g.children_recursive):
        o.hide_render = (g != cover)
# also hide custom objects not under root? they are under root groups, already hidden.
cam=bpy.data.objects['Camera']; target=bpy.data.objects['Camera target']
scene.render.resolution_x=500; scene.render.resolution_y=500
scene.render.image_settings.file_format='PNG'
try: scene.eevee.taa_render_samples=8
except: pass
os.makedirs(r'C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\renders\angles', exist_ok=True)
for az in (-80,-50,-28,0,30,60,90,120):
    r=0.45; el=math.radians(12); a=math.radians(az)
    t=Vector((0,0,0.085))
    cam.location=t+Vector((r*math.cos(el)*math.sin(a), -r*math.cos(el)*math.cos(a), r*math.sin(el)))
    target.location=t
    scene.render.filepath=fr'C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\video_cansat\renders\angles\shell_{az:+04d}.png'
    bpy.ops.render.render(write_still=True)
    print('RENDER', az)
