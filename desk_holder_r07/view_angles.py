from pathlib import Path
import bpy
from mathutils import Vector

root = Path(__file__).parent / "angles"
root.mkdir(exist_ok=True)
scene = bpy.context.scene
extra = bpy.data.objects["earbud_bin_r07_p44.001"]
extra.hide_set(False)
camera = bpy.data.cameras.new("Views")
camera.type = "ORTHO"
camera.clip_end = 5000
obj = bpy.data.objects.new("Views", camera)
scene.collection.objects.link(obj)
scene.camera = obj
scene.display.shading.color_type = "OBJECT"
scene.display.shading.show_cavity = True
scene.display.shading.show_object_outline = True
scene.render.image_settings.file_format = "JPEG"
scene.render.resolution_percentage = 100
views = [(0.58,-1,-0.45),(0,-1,0),(1,0,0),(-1,0,0),(-0.6,1,-0.5),
         (0,1,0),(0,0,-1),(0,0,1),(0.5,-1,0.6),(-0.6,-1,-0.95)]
for index, direction in enumerate(views):
    center = Vector((28,94,-71))
    delta = Vector(direction).normalized()
    obj.location = center + delta*900
    obj.rotation_euler = (-delta).to_track_quat("-Z","Y").to_euler()
    camera.ortho_scale = [415,353,307,307,415,353,354,354,420,450][index]
    for mode in range(2):
        extra.hide_render = not mode
        for size, quality in ((1200,94),(480,78)):
            scene.render.resolution_x = size
            scene.render.resolution_y = int(size * .78)
            scene.render.image_settings.quality = quality
            scene.render.filepath = str(root / f"{size}-{index}-{mode}.jpg")
            bpy.ops.render.render(write_still=True)
