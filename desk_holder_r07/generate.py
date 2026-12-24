"""Desk-edge holders for a 15 mm top. All coordinates are millimetres."""

import argparse
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mesh_harness import (
    check_export, check_mesh, export_stl, link_with_outward_normals,
    render_views, revolve, setup_scene,
)


def prism(name, polygon, low, high, axis):
    if axis == "z":
        vertices = [(a, b, c) for c in (low, high) for a, b in polygon]
    else:
        vertices = [(c, a, b) for c in (low, high) for a, b in polygon]
    count = len(polygon)
    faces = [tuple(reversed(range(count))), tuple(range(count, 2 * count))]
    for i in range(count):
        nxt = (i + 1) % count
        faces.append((i, nxt, nxt + count, i + count))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    return link_with_outward_normals(name, mesh)


def octagon(x0, x1, y0, y1, corner):
    return [
        (x0 + corner, y0), (x1 - corner, y0),
        (x1, y0 + corner), (x1, y1 - corner),
        (x1 - corner, y1), (x0 + corner, y1),
        (x0, y1 - corner), (x0, y0 + corner),
    ]


def regular_polygon(x, y, radius, sides, angle=0):
    return [
        (x + radius * math.cos(angle + math.tau * i / sides),
         y + radius * math.sin(angle + math.tau * i / sides))
        for i in range(sides)
    ]


def boolean(body, tool, operation):
    modifier = body.modifiers.new(operation, "BOOLEAN")
    modifier.operation = operation
    modifier.solver = "EXACT"
    modifier.object = tool
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.data.objects.remove(tool, do_unlink=True)


def pressure_pad():
    return revolve("pressure_pad_r07_od22", [
        (0, 0), (0, 10.6), (0.4, 11), (3.6, 11), (4, 10.6),
        (4, 3.55), (3.8, 3.35), (2.2, 3.35), (2.2, 0),
    ])


def box(name, x0, x1, y0, y1, z0, z1):
    return prism(name, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, "z")


def expect_hit(obj, origin, direction, expected, axis):
    hit, point, _, _ = obj.ray_cast(Vector(origin), Vector(direction))
    if not hit or abs(point[axis] - expected) > 0.001:
        raise ValueError(f"Unexpected surface at {origin}: {hit}, {list(point)}")


def save_stl(obj, out, expected, transform):
    obj.data.transform(transform)
    bpy.context.view_layer.update()
    report = check_mesh(obj)
    if tuple(report["bounds_mm"]) != expected:
        raise ValueError((obj.name, report["bounds_mm"], expected))
    report["stl"] = check_export(export_stl(obj, out / (obj.name + ".stl")), report)
    obj.data.transform(transform.inverted())
    bpy.context.view_layer.update()
    return report


PEG_X = (-22, 22)
M6_X = (-33, 33)
M6_Y = 24
FRONT_Y, REAR_Y, CASE_X = 48, 146, 120
IDENTITY = Matrix.Identity(4)
FLOOR = 10.5
PEG_HEIGHT = 1.4


def round_cut(body, name, x, y, radius, low, high, sides=64):
    boolean(body, prism(name, regular_polygon(x, y, radius, sides), low, high, "z"),
            "DIFFERENCE")


def add_module_interface(body):
    for x in PEG_X:
        cutter = revolve("Stepped fastening bore", [
            (-1, 0), (-1, 4.8), (1.8, 4.8), (1.8, 2.25),
            (6, 2.25), (6, 4.05), (12, 4.05), (12, 0),
        ], segments=64)
        cutter.data.transform(Matrix.Translation((x, 0, 0)))
        boolean(body, cutter, "DIFFERENCE")
    return body


def make_hook():
    body = prism("headphone_hook_r07_p44", octagon(-31, 31, -21, 28, 3), 0, 10.5, "z")
    # z is down when installed. The entry faces the desktop edge.
    section = [
        (20, 7), (28, 7), (30, 59), (25, 67), (17, 70), (-33, 66),
        (-40, 63), (-40, 51), (-36, 48), (-31, 48), (-27, 55),
        (-24, 58), (18, 58), (20, 53),
    ]
    boolean(body, prism("Broad headband saddle", section, -25, 25, "x"), "UNION")
    return add_module_interface(body)


def make_blank():
    plate = prism("module_blank_r07_p44", octagon(-31, 31, -16, 16, 3), 0, 10.5, "z")
    return add_module_interface(plate)


def assert_separate(first, second, first_matrix, second_matrix, name):
    fixed = first.copy()
    fixed.data = first.data.copy()
    movable = second.copy()
    movable.data = second.data.copy()
    bpy.context.scene.collection.objects.link(fixed)
    bpy.context.scene.collection.objects.link(movable)
    fixed.data.transform(first_matrix)
    movable.data.transform(second_matrix)
    bpy.context.view_layer.update()
    boolean(fixed, movable, "INTERSECT")
    if fixed.data.polygons:
        raise ValueError(f"Solid interference in {name}")
    bpy.data.objects.remove(fixed, do_unlink=True)


def mount(x, y, rear=False, lift=0):
    rotation = (1, -1) if rear else (-1, 1)
    return Matrix(((rotation[0], 0, 0, x), (0, rotation[1], 0, y),
                   (0, 0, -1, -38 - lift), (0, 0, 0, 1)))


def make_base():
    profile = [(-12, 7), (-9, 10), (41, 10), (44, 7), (44, 0),
               (0, 0), (0, -23), (157, -23), (157, -35),
               (154, -38), (-8, -38), (-12, -33)]
    base = prism("underdesk_base_r07_d15", profile, -46, 46, "x")
    wing = octagon(37, 153, 33, 68, 4)
    boolean(base, prism("Side station support", wing, -38, -23, "z"), "UNION")
    for center_x, y in ((0, FRONT_Y), (CASE_X, FRONT_Y), (0, REAR_Y)):
        for offset in PEG_X:
            x = center_x + offset
            peg = regular_polygon(x, y, 4.5, 64)
            boolean(base, prism("Locator boss", peg, -39.4, -37, "z"), "UNION")
            round_cut(base, "M4 clearance", x, y, 2.25, -42, -21)
            round_cut(base, "M4 nut seat", x, y, 7.4 / math.sqrt(3), -32, -21, 6)
    for x in M6_X:
        round_cut(base, "M6 clearance", x, M6_Y, 3.4, -40, -22)
        round_cut(base, "M6 nut seat", x, M6_Y, 10.5 / math.sqrt(3), -28.5, -22, 6)
    return base


def hanging_bin(name, width, y0, y1, floor, lip, notch):
    # The module's positive Z points downward after installation.
    x0, x1 = -width / 2, width / 2
    body = prism(name, octagon(x0, x1, y0, y1, 4), floor - lip, floor + FLOOR, "z")
    inside = octagon(x0 + 4, x1 - 4, y0 + 4, y1 - 4, 1.5)
    boolean(body, prism("Tray interior", inside, floor - lip - 2, floor, "z"), "DIFFERENCE")
    finger = octagon(-notch / 2, notch / 2, y0 - 3, y0 + 8, 2)
    boolean(body, prism("Front grip clearance", finger, floor - lip - 2, floor - 1.5, "z"),
            "DIFFERENCE")
    bridge = [(-13, 0), (15, 0), (15, 10.5), (-13, 10.5)]
    # Across the top, the flange reaches both side supports.
    flange = prism("Mounting flange", bridge, x0, x1, "x")
    side = [(-11, 7), (14, 7), (17, 15), (y1 - 8, floor - 17),
            (y1 - 8, floor + 1), (-14, floor + 1), (-14, 20)]
    for a, b in ((x0 + .35, x0 + 4), (x1 - 4, x1 - .35)):
        boolean(body, prism("Suspension side", side, a, b, "x"), "UNION")
    boolean(body, flange, "UNION")
    bottom = floor + FLOOR
    for x in PEG_X:
        peg = regular_polygon(x, 0, 4.5, 64)
        boolean(body, prism("Lower locator", peg, bottom-1, bottom+PEG_HEIGHT, "z"), "UNION")
        round_cut(body, "Recessed M4 nut", x, 0, 7.4/math.sqrt(3), floor-1, floor+3.8, 6)
        round_cut(body, "Lower M4 through hole", x, 0, 2.25, floor-1, bottom+2)
    return add_module_interface(body)


def check_installation(base, modules, blank, poses):
    checks = []
    for part in (*modules, blank):
        for x, y, rear in ((0, FRONT_Y, False), (CASE_X, FRONT_Y, False), (0, REAR_Y, True)):
            name = f"{part.name} at x={x}, y={y}"
            assert_separate(base, part, IDENTITY, mount(x, y, rear, .01), name)
            checks.append(name)
    for i, first in enumerate(modules):
        for j in range(i + 1, len(modules)):
            assert_separate(first, modules[j], poses[i], poses[j], "installed modules")
    checks.append("installed modules against one another")
    item_flows = {
        "DualSense insertion": (-80, 80, -106, 115, -116.5, -50.5),
        "DualSense lowering": (-80, 80, 9, 115, -120.9, -50.5),
        "earbud case insertion": (100, 140, -65, 86, -82.5, -56),
        "earbud case lowering": (100, 140, 21.4, 86, -91.9, -56),
    }
    for x in M6_X:
        knob = prism("Clamp knob check", regular_polygon(x, M6_Y, 9, 64), -50, -43, "z")
        for module, pose in zip(modules, poses):
            assert_separate(module, knob, pose, IDENTITY, "clamp knob")
        for name, limits in item_flows.items():
            gauge = box(name, *limits)
            assert_separate(knob, gauge, IDENTITY, IDENTITY, name + " against knob")
            bpy.data.objects.remove(gauge, do_unlink=True)
        bpy.data.objects.remove(knob, do_unlink=True)
    checks.append("installed modules against both clamp knobs")
    head_flows = {
        "headband insertion": (-106, 106, 129, 196, -85, -56),
        "headband lowering": (-106, 106, 129, 169, -95.9, -56),
        "left earcup": (-106, -28, 129, 196, -310, -92),
        "right earcup": (28, 106, 129, 196, -310, -92),
    }
    for name, limits in {**item_flows, **head_flows}.items():
        gauge = box(name, *limits)
        for part, pose in zip((base, *modules), (IDENTITY, *poses)):
            assert_separate(part, gauge, pose, IDENTITY, name + " against " + part.name)
        bpy.data.objects.remove(gauge, do_unlink=True)
        checks.append(name)
    # Test the whole approach, including the two cylindrical locators.
    for parent, depth, x in ((modules[0], 83 + FLOOR, 0), (modules[1], 54 + FLOOR, CASE_X)):
        for child in (blank, modules[1]):
            for gap in (1.5, .7, .01):
                pose = mount(x, FRONT_Y, lift=depth+gap)
                for other, other_pose in zip((base, *modules), (IDENTITY, *poses)):
                    assert_separate(other, child, other_pose, pose, "lower mounting")
            for name, limits in {**item_flows, **head_flows}.items():
                gauge = box(name, *limits)
                assert_separate(child, gauge, pose, IDENTITY, name)
                bpy.data.objects.remove(gauge, do_unlink=True)
            checks.append(f"{parent.name} + {child.name}: approach, fit and existing item paths")
        for offset in PEG_X:
            expect_hit(parent, (offset+3, 0, depth-13), (0, 0, 1), depth-FLOOR+3.8, 2)
            expect_hit(parent, (offset+3, 0, depth+4), (0, 0, -1), depth+PEG_HEIGHT, 2)
    return checks


def make_preview(base, modules, pad, poses, out):
    extra = modules[1].copy()
    extra.data = modules[1].data.copy()
    bpy.context.scene.collection.objects.link(extra)
    extra.data.transform(mount(CASE_X, FRONT_Y, lift=54+FLOOR))
    extra.color = (0.95, 0.53, 0.17, 1)
    extra.hide_render = True
    base.color = (0.21, 0.29, 0.35, 1)
    for part, pose, color in zip(modules, poses, (
        (0.24, 0.53, 0.65, 1), (0.31, 0.61, 0.56, 1), (0.25, 0.49, 0.65, 1),
    )):
        part.data.transform(pose)
        part.color = color
    desk = box("15 mm top", -130, 186, 0, 200, -16, -1)
    desk.color = (0.65, 0.47, 0.33, 1)
    for x in M6_X:
        puck = pad.copy()
        bpy.context.scene.collection.objects.link(puck)
        puck.rotation_euler.x = math.pi
        puck.location = (x, M6_Y, -17)
        puck.color = (0.13, 0.18, 0.2, 1)
        knob = prism("M6 screw knob", regular_polygon(x, M6_Y, 9, 64), -49, -43, "z")
        knob.color = (0.13, 0.18, 0.2, 1)
    bpy.data.objects.remove(pad, do_unlink=True)
    frame = box("installed_r07", -130, 186, -12, 200, -132, 14)
    frame.hide_render = True
    bpy.context.view_layer.update()
    render_views(frame, out, size=1000, color_type="OBJECT", frame_scale=1.35,
                 views={"front": (0.53, -1, -0.40), "rear": (-0.55, 1, -0.55),
                        "underside": (0.15, 0.04, -1), "side": (-1, 0, 0)})
    extra.hide_render = False
    render_views(frame, out, size=1100, color_type="OBJECT", frame_scale=1.28,
                 views={"stack": (0.38, -1, -0.12)})
    extra.hide_render = True
    extra.hide_set(True)
    bpy.data.objects.remove(frame, do_unlink=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    setup_scene()
    base, pad = make_base(), pressure_pad()
    controller = hanging_bin("dualsense_bin_r07_p44", 172, -44, 72, 83, 4, 86)
    case = hanging_bin("earbud_bin_r07_p44", 64, -44, 47, 54, 9, 38)
    expect_hit(controller, (0, 0, 30), (0, 0, 1), 83, 2)
    expect_hit(case, (0, 0, 30), (0, 0, 1), 54, 2)
    hook, blank = make_hook(), make_blank()
    modules = (controller, case, hook)
    poses = (mount(0, FRONT_Y), mount(CASE_X, FRONT_Y), mount(0, REAR_Y, True))
    tests = check_installation(base, modules, blank, poses)
    # Lay the outside of the top jaw on the plate. Other broad surfaces
    # in the clamp require support.
    upside_down = Matrix(((1, 0, 0, 0), (0, -1, 0, 0),
                          (0, 0, -1, 10), (0, 0, 0, 1)))
    reports = [save_stl(base, out, (199, 169, 49.4), upside_down)]
    for part, dimensions in ((controller, (94.9, 116, 172)), (case, (65.9, 91, 64))):
        side_down = Matrix(((0, 0, 1, 0), (0, 1, 0, 0),
                            (-1, 0, 0, dimensions[2]/2), (0, 0, 0, 1)))
        reports.append(save_stl(part, out, dimensions, side_down))
    for part, dimensions in ((hook, (62, 70, 70)), (pad, (22, 22, 4)),
                             (blank, (62, 32, 10.5))):
        reports.append(save_stl(part, out, dimensions, IDENTITY))
    (out / "mesh_report_r07.json").write_text(json.dumps(
        {"parts": reports, "clearance_checks": tests}, indent=2) + "\n")
    parts = (base, *modules, pad, blank)
    for part in parts:
        for other in parts:
            other.hide_render = other != part
        render_views(part, out / "views", size=450)
    for part in parts:
        part.hide_render = False
    bpy.data.objects.remove(blank, do_unlink=True)
    make_preview(base, modules, pad, poses, out)
    bpy.ops.wm.save_as_mainfile(filepath=str((out / "desk_holder_r07.blend").resolve()))


if __name__ == "__main__":
    main()


