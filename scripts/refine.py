"""在独立的 Blender 进程中精修。仅打开可信任的本地工程。"""
import hashlib
import json
from pathlib import Path
import sys

import bpy
import bmesh
from mathutils import Vector

out, width, samples, base = sys.argv[sys.argv.index("--")+1:]
out = Path(out)
source = json.loads((out/"scene.json").read_text(encoding="utf8"))
if base:
    bpy.ops.wm.open_mainfile(filepath=base, load_ui=False, use_scripts=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
objects = bpy.data.objects
old = {obj["scene_id"]: obj for obj in scene.objects if "scene_id" in obj}
before = set(scene.objects)
bpy.ops.import_scene.gltf(filepath=str(out/"source.glb"), merge_vertices=True)
incoming = {obj.name.split(".")[0]: obj for obj in scene.objects if obj not in before}
report = {"新增": [], "更新": [], "沿用": [], "保留旧件": [], "锁定": []}


def material(key):
    code = source["palette"][key]
    title = f"表面_{key}_{code}"
    if title in bpy.data.materials:
        return bpy.data.materials[title]
    m = bpy.data.materials.new(title)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes.get("Principled BSDF")
    color = [((c/255+.055)/1.055)**2.4 for c in bytes.fromhex(code)] + [1]
    shader.inputs["Base Color"].default_value = color
    shader.inputs["Roughness"].default_value = .42
    if key == "brass":
        shader.inputs["Metallic"].default_value = .88
        shader.inputs["Roughness"].default_value = .27
    if key == "lamp":
        shader.inputs["Emission Color"].default_value = color
        shader.inputs["Emission Strength"].default_value = 5
    if key in ("oak","dark","linen","wool","lime"):
        wood = key in ("oak","dark")
        shader.inputs["Roughness"].default_value = .44 if wood else .83
        coord = nodes.new("ShaderNodeTexCoord")
        scale = nodes.new("ShaderNodeVectorMath")
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = (3,96,8) if wood else (160,160,160)
        links.new(coord.outputs["Object"],scale.inputs[0])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1
        noise.inputs["Detail"].default_value = 3
        links.new(scale.outputs[0],noise.inputs[0])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .38
        bump.inputs["Distance"].default_value = .002 if wood else .0013
        links.new(noise.outputs["Fac"],bump.inputs["Height"])
        links.new(bump.outputs["Normal"],shader.inputs["Normal"])
        # 保持基础色可直接导出，程序化凹凸限于离线渲染。
        for node, pos in zip((coord,scale,noise,bump),[(-1300,0),(-1060,0),(-820,0),(-540,0)]):
            node.location = pos
    return m


for p in source["parts"]:
    key = p["id"]
    new = incoming[key]
    prev = old.pop(key, None)
    signature = hashlib.sha256(json.dumps([p,source["palette"][p["material"]]],
                                          sort_keys=True).encode()).hexdigest()
    if prev and (prev.get("keep_mesh") or prev.get("source_hash") == signature):
        report["锁定" if prev.get("keep_mesh") else "沿用"].append(key)
        objects.remove(new, do_unlink=True)
        continue
    if prev:
        prev.data = new.data
        prev.matrix_world = new.matrix_world
        objects.remove(new, do_unlink=True)
        obj = prev
        report["更新"].append(key)
    else:
        obj = new
        report["新增"].append(key)
    obj["scene_id"], obj["source_hash"] = key, signature
    obj["keep_mesh"] = False
    mesh = obj.data
    mesh.materials.clear()
    mesh.materials.append(material(p["material"]))
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=.00001)
    bmesh.ops.dissolve_limit(bm, angle_limit=.001, verts=list(bm.verts), edges=list(bm.edges))
    if p.get("shape") == "sphere":
        for face in bm.faces:
            face.smooth = True
    elif p.get("shape") == "cyl":
        for face in bm.faces:
            face.smooth = abs(face.normal.z) < .9
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    mod = obj.modifiers.get("边缘精修") or obj.modifiers.new("边缘精修","BEVEL")
    mod.width = min(min(p["size"])*.32, .065 if p["material"]=="linen" else .009)
    mod.segments = 6 if p["material"]=="linen" else 3
    mod.harden_normals = True
    mod.limit_method = "ANGLE"

report["保留旧件"] = sorted(old)
(out/"sync.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")


def aim(obj, pos, target):
    obj.location = pos
    obj.rotation_euler = (Vector(target)-Vector(pos)).to_track_quat("-Z","Y").to_euler()


def link(name, data):
    obj = objects.new(name,data)
    scene.collection.objects.link(obj)
    return obj


if not base:
    scene.world = bpy.data.worlds.new("柔光天幕")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (.84,.9,1,1)
    bg.inputs[1].default_value = .78
    eye, focus = source["camera"], source["target"]
    scale = (Vector(eye)-Vector(focus)).length / 3
    fill = [(eye[0]+focus[0])/2, (eye[1]+focus[1])/2, max(eye[2],focus[2])+.65*scale]
    default = [[fill, focus, 1.8*scale, 120*scale**2, [1,.95,.88]]]
    for i, (pos, target, size, power, color) in enumerate(source.get("lights",default)):
        data = bpy.data.lights.new("区域光","AREA")
        data.energy, data.size, data.color = power, size, color
        aim(link(f"柔光_{i}",data), pos, target)
    sun = bpy.data.lights.new("斜阳","SUN")
    sun.energy = source.get("sun", 3)
    sun.angle = .055
    sun.color = (1,.84,.66)
    aim(link("斜阳",sun),(-5,-3,3),(0,1,.3))
    scene.camera = link("模型视角", bpy.data.cameras.new("广角"))
    scene.camera.data.lens = 30

aim(scene.camera,source["camera"],source["target"])
distance = (Vector(source["camera"])-Vector(source["target"])).length
scene.camera.data.clip_start = min(.01, distance*.001)
scene.camera.data.clip_end = max(1000, distance*10)
scene.render.engine = "CYCLES"
scene.cycles.samples = int(samples)
scene.cycles.use_denoising = True
scene.render.resolution_x = int(width)
scene.render.resolution_y = int(width)*9//16
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = "//preview.png"
bpy.ops.wm.save_as_mainfile(filepath=str(out/"model.blend"))
bpy.ops.export_scene.gltf(filepath=str(out/"model.glb"), export_format="GLB",
                          export_apply=True, export_cameras=False, export_lights=False, export_extras=False)
bpy.ops.render.render(write_still=True)
