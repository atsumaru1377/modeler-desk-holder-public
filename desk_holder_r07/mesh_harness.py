"""Harness for an AI agent modeling print parts in Blender. Coordinates are mm.

Build -> check_mesh -> export_stl -> check_export -> render_views, then look at
the images and fix the generator. Import from a generator run with:
  Blender --background --factory-startup --python-exit-code 1 --python gen.py -- ...
"""

import math
from pathlib import Path
import struct

import bmesh
import bpy
from mathutils import Vector

TAU = 2 * math.pi


def setup_scene():
    """Empty scene in mm: Metric, scale_length=0.001, coordinates are mm."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    units = bpy.context.scene.unit_settings
    units.system = "METRIC"
    units.scale_length = 0.001
    units.length_unit = "MILLIMETERS"


def chamfered_outer_rows(radius, height, chamfer=0.35):
    """Outer profile of a cylinder with 45-degree chamfers top and bottom."""
    return [(0, radius - chamfer), (chamfer, radius),
            (height - chamfer, radius), (height, radius - chamfer)]


def revolve(name, rows, segments=256):
    """Closed solid of revolution from a closed (z, radius) profile.

    rows goes around the profile once (outer side up, inner side down).
    radius may be a number, 0 (a point on the axis), or a function of angle.
    No booleans: shoulders share vertices, so the mesh is closed by construction.
    """
    vertices, rings = [], []
    for z, radius in rows:
        ids = []
        if not callable(radius) and radius == 0:
            ids = [len(vertices)]
            vertices.append((0, 0, z))
        else:
            for i in range(segments):
                angle = TAU * i / segments
                r = radius(angle) if callable(radius) else radius
                ids.append(len(vertices))
                vertices.append((r * math.cos(angle), r * math.sin(angle), z))
        rings.append(ids)
    faces = []
    for a, b in zip(rings, rings[1:] + rings[:1]):
        if len(a) == len(b) == 1:
            continue
        for i in range(segments):
            j = (i + 1) % segments
            if len(a) == 1:
                faces.append((a[0], b[j], b[i]))
            elif len(b) == 1:
                faces.append((a[i], a[j], b[0]))
            else:
                faces.append((a[i], a[j], b[j], b[i]))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    return link_with_outward_normals(name, mesh)


def link_with_outward_normals(name, mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def check_mesh(obj):
    """Raise unless closed, consistent, single component and positive volume."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    invalid = sum(not e.is_manifold or not e.is_contiguous for e in bm.edges)
    degenerate = sum(f.calc_area() < 1e-10 for f in bm.faces)
    todo, components = set(bm.verts), 0
    while todo:
        components += 1
        stack = [todo.pop()]
        while stack:
            for edge in stack.pop().link_edges:
                for v in edge.verts:
                    if v in todo:
                        todo.remove(v)
                        stack.append(v)
    volume = bm.calc_volume(signed=True)
    bm.free()
    if not (invalid == degenerate == 0 and components == 1 and volume > 0):
        raise ValueError(f"{obj.name}: invalid={invalid} degenerate={degenerate} "
                         f"components={components} volume={volume:.3f}")
    coords = [obj.matrix_world @ v.co for v in obj.data.vertices]
    low = [min(c[i] for c in coords) for i in range(3)]
    high = [max(c[i] for c in coords) for i in range(3)]
    return {"name": obj.name, "components": components,
            "solid_volume_mm3": round(volume, 2),
            "bounds_mm": [round(high[i] - low[i], 3) for i in range(3)],
            "bottom_z_mm": round(low[2], 6)}


def export_stl(obj, path, header="units mm"):
    """Binary STL of the world-space mesh. Units are mm (STL itself has none)."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    world = obj.matrix_world
    path = Path(path)
    with path.open("wb") as f:
        f.write(header.encode()[:80].ljust(80, b"\0"))
        f.write(struct.pack("<I", len(mesh.loop_triangles)))
        for tri in mesh.loop_triangles:
            p = [world @ mesh.vertices[i].co for i in tri.vertices]
            n = (p[1] - p[0]).cross(p[2] - p[0]).normalized()
            f.write(struct.pack("<12fH", *n, *p[0], *p[1], *p[2], 0))
    return path


def check_export(path, expected):
    """Read the STL back and compare with check_mesh(); bottom must sit at z=0."""
    path = Path(path)
    low, high, terms = [math.inf] * 3, [-math.inf] * 3, []
    with path.open("rb") as f:
        f.read(80)
        count = struct.unpack("<I", f.read(4))[0]
        if path.stat().st_size != 84 + 50 * count:
            raise ValueError(f"{path}: truncated STL")
        for _ in range(count):
            d = struct.unpack("<12fH", f.read(50))
            a, b, c = d[3:6], d[6:9], d[9:12]
            terms.append((a[0] * (b[1] * c[2] - b[2] * c[1])
                          + a[1] * (b[2] * c[0] - b[0] * c[2])
                          + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6)
            for p in (a, b, c):
                for i in range(3):
                    low[i], high[i] = min(low[i], p[i]), max(high[i], p[i])
    volume = math.fsum(terms)
    bounds = [high[i] - low[i] for i in range(3)]
    if abs(low[2]) > 1e-5:
        raise ValueError(f"{path}: bottom z={low[2]}, expected 0")
    if any(abs(x - y) > 0.001 for x, y in zip(bounds, expected["bounds_mm"])):
        raise ValueError(f"{path}: bounds {bounds} != {expected['bounds_mm']}")
    if abs(volume - expected["solid_volume_mm3"]) > 0.1:
        raise ValueError(f"{path}: volume {volume} != {expected['solid_volume_mm3']}")
    return {"triangles": count, "bounds_mm": [round(v, 3) for v in bounds],
            "signed_volume_mm3": round(volume, 2)}


VIEWS = {
    "iso": (1.0, -1.0, 0.8),
    "front": (0.0, -1.0, 0.0),
    "side": (1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0),
}


def render_views(obj, out_dir, size=600, views=VIEWS, color_type="SINGLE", frame_scale=1.6):
    """Orthographic Workbench renders of obj, framed to its bounds.

    Returns the PNG paths. The agent reads them to check the shape itself:
    numbers alone miss a closed, right-sized mesh with the wrong shape.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = color_type
    scene.display.shading.show_cavity = True
    scene.display.shading.show_object_outline = True
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    center = sum(corners, Vector()) / 8
    span = max((max(c[i] for c in corners) - min(c[i] for c in corners)) for i in range(3))
    cam_data = bpy.data.cameras.new("harness_cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = span * frame_scale
    cam_data.clip_end = span * 20
    cam = bpy.data.objects.new("harness_cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    paths = []
    for name, direction in views.items():
        d = Vector(direction).normalized()
        cam.location = center + d * span * 4
        # Camera looks along -d; world Z is up in the image (Y for the top view).
        quat = (-d).to_track_quat("-Z", "Y")
        cam.rotation_euler = quat.to_euler()
        path = out_dir / f"{obj.name}_{name}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        paths.append(path)
    bpy.data.objects.remove(cam, do_unlink=True)
    return paths
