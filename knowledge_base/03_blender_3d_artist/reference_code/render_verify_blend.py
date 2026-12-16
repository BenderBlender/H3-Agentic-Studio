"""Independent headless Blender 5.2 verification renderer.

Usage:
  blender.exe --background --factory-startup --python render_verify_blend.py -- \
    --blend scene.blend --out verify_dir --samples 64
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

TEMP_DIR = r"V:\Tela_Cache\tmp"
WIDTH = 1280
HEIGHT = 720
MAX_PROP_DIM = 40.0


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Verify .blend in headless Blender 5.2.")
    parser.add_argument("--blend", required=True, help="Path to scene.blend")
    parser.add_argument("--out", required=True, help="Output directory")
    parser.add_argument("--samples", type=int, default=64, help="Cycles samples for beauty/clay passes")
    return parser.parse_args(argv)


def _enable_cycles_gpu(scene: bpy.types.Scene) -> str:
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    backend_used = "CPU"
    for compute_type in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = compute_type
            prefs.refresh_devices()
            gpu_devs = [d for d in prefs.devices if d.type == compute_type]
            if gpu_devs:
                for d in prefs.devices:
                    d.use = d.type == compute_type
                scene.cycles.device = "GPU"
                backend_used = compute_type
                break
        except Exception:
            continue
    if backend_used == "CPU":
        scene.cycles.device = "CPU"
    scene.cycles.use_denoising = True
    return backend_used


def _collect_stats(scene: bpy.types.Scene, orig_meta: dict) -> dict:
    deps = bpy.context.evaluated_depsgraph_get()
    visible_meshes = [o for o in scene.objects if o.type == "MESH" and not o.hide_render]
    all_meshes = [o for o in scene.objects if o.type == "MESH"]
    total_tris = 0
    for obj in visible_meshes:
        eval_obj = obj.evaluated_get(deps)
        me = eval_obj.to_mesh()
        if me is not None:
            me.calc_loop_triangles()
            total_tris += len(me.loop_triangles)
            eval_obj.to_mesh_clear()

    missing_images = []
    for img in bpy.data.images:
        if img.source == "FILE" and not img.packed_file:
            abspath = bpy.path.abspath(img.filepath, library=img.library)
            if not abspath or not os.path.isfile(abspath):
                missing_images.append(img.filepath or img.name)

    cam = scene.camera
    return {
        "orig_engine": orig_meta["engine"],
        "orig_resolution": [orig_meta["res_x"], orig_meta["res_y"], orig_meta["res_pct"]],
        "orig_samples": orig_meta["samples"],
        "orig_view_transform": orig_meta["view_transform"],
        "mesh_count_total": len(all_meshes),
        "mesh_count_visible": len(visible_meshes),
        "evaluated_triangles": total_tris,
        "light_count": sum(1 for o in scene.objects if o.type == "LIGHT" and not o.hide_render),
        "camera_count": sum(1 for o in scene.objects if o.type == "CAMERA"),
        "material_count": len(bpy.data.materials),
        "active_camera": cam.name if cam else None,
        "camera_lens_mm": round(float(cam.data.lens), 3) if cam and cam.type == "CAMERA" else None,
        "camera_sensor_width_mm": round(float(cam.data.sensor_width), 3) if cam and cam.type == "CAMERA" else None,
        "missing_external_images": missing_images,
    }


def _compute_depth_range(scene: bpy.types.Scene, cam: bpy.types.Object) -> tuple[float, float]:
    inv_cam = cam.matrix_world.inverted()
    visible_meshes = [o for o in scene.objects if o.type == "MESH" and not o.hide_render]
    core_meshes = [o for o in visible_meshes if max(o.dimensions) <= MAX_PROP_DIM] or visible_meshes

    z_vals = []
    for obj in core_meshes:
        for corner in obj.bound_box:
            cam_pt = inv_cam @ (obj.matrix_world @ Vector(corner))
            depth = -float(cam_pt.z)
            if depth > 0.05:
                z_vals.append(depth)
    if not z_vals:
        return 1.5, 30.0
    arr = np.asarray(z_vals, dtype=np.float64)
    p02 = float(np.percentile(arr, 2))
    p98 = float(np.percentile(arr, 98))
    near = max(0.5, p02)
    far = max(near + 2.0, p98)
    return round(near, 3), round(far, 3)


def _make_clay_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="__verify_clay_mat")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.5, 0.5, 0.5, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.78
    mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_depth_material(near: float, far: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="__verify_depth_mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    cam_data = nt.nodes.new("ShaderNodeCameraData")
    map_range = nt.nodes.new("ShaderNodeMapRange")
    map_range.clamp = True
    map_range.inputs["From Min"].default_value = near
    map_range.inputs["From Max"].default_value = far
    map_range.inputs["To Min"].default_value = 1.0
    map_range.inputs["To Max"].default_value = 0.0
    emit = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(cam_data.outputs["View Z Depth"], map_range.inputs["Value"])
    nt.links.new(map_range.outputs["Result"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def _make_black_world() -> bpy.types.World:
    world = bpy.data.worlds.new(name="__verify_black_world")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bg.inputs["Strength"].default_value = 0.0
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def _create_alt_3q_camera(scene: bpy.types.Scene, orig_cam: bpy.types.Object) -> bpy.types.Object:
    visible_meshes = [o for o in scene.objects if o.type == "MESH" and not o.hide_render]
    core_meshes = [o for o in visible_meshes if max(o.dimensions) <= MAX_PROP_DIM] or visible_meshes
    pts = []
    for obj in core_meshes:
        for corner in obj.bound_box:
            pts.append(obj.matrix_world @ Vector(corner))
    if pts:
        arr = np.asarray([(p.x, p.y, p.z) for p in pts], dtype=np.float64)
        min_v = arr.min(axis=0)
        max_v = arr.max(axis=0)
        center = Vector(((min_v[0] + max_v[0]) * 0.5, (min_v[1] + max_v[1]) * 0.5, (min_v[2] + max_v[2]) * 0.5))
        radius = float(np.linalg.norm(max_v - min_v) * 0.5)
    else:
        center = Vector((0.0, 0.0, 1.0))
        radius = 4.0

    vec = orig_cam.matrix_world.translation - center
    base_az = math.atan2(vec.y, vec.x) if vec.xy.length > 0.01 else -math.pi * 0.5
    az = base_az + math.radians(50.0)
    el = math.radians(35.0)
    dist = max(4.0, radius * 1.55)
    cam_pos = center + Vector(
        (
            dist * math.cos(el) * math.cos(az),
            dist * math.cos(el) * math.sin(az),
            dist * math.sin(el),
        )
    )
    cam_data = bpy.data.cameras.new(name="__verify_alt3q_cam_data")
    cam_data.lens = 35.0
    cam_obj = bpy.data.objects.new(name="__verify_alt3q_cam", object_data=cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = cam_pos
    direction = (center - cam_pos).normalized()
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return cam_obj


def main() -> int:
    args = _parse_args()
    os.makedirs(TEMP_DIR, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)

    bpy.context.preferences.filepaths.temporary_directory = TEMP_DIR
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))

    scene = bpy.context.scene
    orig_meta = {
        "engine": scene.render.engine,
        "res_x": scene.render.resolution_x,
        "res_y": scene.render.resolution_y,
        "res_pct": scene.render.resolution_percentage,
        "samples": getattr(scene.cycles, "samples", None),
        "view_transform": scene.view_settings.view_transform,
    }

    backend_used = _enable_cycles_gpu(scene)
    scene.render.resolution_x = WIDTH
    scene.render.resolution_y = HEIGHT
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"

    if scene.camera is None:
        cams = [o for o in scene.objects if o.type == "CAMERA"]
        if not cams:
            raise RuntimeError("No camera found in scene.blend")
        scene.camera = cams[0]

    main_cam = scene.camera
    stats = _collect_stats(scene, orig_meta)
    stats["cycles_backend"] = backend_used

    view_layer = bpy.context.view_layer
    orig_override = view_layer.material_override
    orig_world = scene.world
    orig_vt = scene.view_settings.view_transform
    orig_denoise = scene.cycles.use_denoising

    # 1. Reopen beauty render
    scene.cycles.samples = max(16, int(args.samples))
    scene.cycles.use_denoising = True
    scene.render.filepath = os.path.join(args.out, "reopen_main.png")
    bpy.ops.render.render(write_still=True)

    # 2. Clay render (neutral gray override, scene lighting preserved)
    clay_mat = _make_clay_material()
    view_layer.material_override = clay_mat
    scene.render.filepath = os.path.join(args.out, "clay_main.png")
    bpy.ops.render.render(write_still=True)

    # 3. Linear depth render (near=bright, far=dark, sky=#000000)
    near, far = _compute_depth_range(scene, main_cam)
    stats["depth_near_m"] = near
    stats["depth_far_m"] = far
    depth_mat = _make_depth_material(near, far)
    black_world = _make_black_world()
    view_layer.material_override = depth_mat
    scene.world = black_world
    for vt in ("Raw", "Standard"):
        try:
            scene.view_settings.view_transform = vt
            break
        except Exception:
            continue
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    scene.render.filepath = os.path.join(args.out, "depth_main.png")
    bpy.ops.render.render(write_still=True)

    # Restore beauty overrides for elevated 3/4 view
    view_layer.material_override = orig_override
    scene.world = orig_world
    scene.view_settings.view_transform = orig_vt
    scene.cycles.use_denoising = orig_denoise

    # 4. Elevated 3/4 diagnostic render
    alt_cam = _create_alt_3q_camera(scene, main_cam)
    scene.camera = alt_cam
    scene.cycles.samples = min(48, max(16, int(args.samples)))
    scene.render.filepath = os.path.join(args.out, "alt_3q.png")
    bpy.ops.render.render(write_still=True)
    scene.camera = main_cam

    stats_path = os.path.join(args.out, "stats.json")
    with open(stats_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print("VERIFY_OK:", json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
