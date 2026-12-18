"""从场景清单生成 Sculta 装配，核查节点与坐标，再交给 Blender。"""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def numbers(seq, n, positive=False):
    return (isinstance(seq, list) and len(seq) == n and
            all(type(x) in (int, float) and math.isfinite(x) and
                (x >= .0001 if positive else True) for x in seq))


DIMENSIONS = {"box": 3, "cyl": 2, "sphere": 1}


def part_extent(part):
    size = part["size"]
    if len(size) == 1:
        return [2*size[0]]*3
    if len(size) == 2:
        return [2*size[0], 2*size[0], size[1]]
    return size


def frame(data):
    """没有指定镜头时，按整体包围球安排三分之四视图。"""
    if "camera" in data:
        return data
    low, high = [math.inf]*3, [-math.inf]*3
    for part in data["parts"]:
        for i, (c, length) in enumerate(zip(part["at"], part_extent(part))):
            low[i] = min(low[i], c-length/2)
            high[i] = max(high[i], c+length/2)
    target = [(a+b)/2 for a,b in zip(low,high)]
    diagonal = math.dist(low,high)
    camera = [c + diagonal*d for c,d in zip(target,(1.2,-1.45,.92))]
    return dict(data, camera=camera, target=target, view=data.get("view","orbit"))


def compile_scene(data):
    parts = data["parts"]
    if not parts:
        raise ValueError("场景为空")
    if data.get("view","auto") not in ("auto","orbit","walk"):
        raise ValueError("未知查看模式")
    if "camera" in data or "target" in data or data.get("view") == "walk":
        if not all(numbers(data.get(k), 3) for k in ("camera", "target")) or data["camera"] == data["target"]:
            raise ValueError("请同时提供有效的机位和目标")
    if "sun" in data and (not numbers([data["sun"]],1) or data["sun"] < 0):
        raise ValueError("太阳光强度错误")
    if "lights" in data:
        for pos, target, size, power, color in data["lights"]:
            if not (numbers(pos,3) and numbers(target,3) and pos != target and
                    numbers([size,power],2,True) and numbers(color,3) and all(0<=v<=1 for v in color)):
                raise ValueError("灯光参数错误")
    seen, lines = set(), []
    for i, p in enumerate(parts):
        name = p["id"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name) or name in seen:
            raise ValueError(f"标识重复或格式错误 {name}")
        seen.add(name)
        kind = p.get("shape", "box")
        if kind not in DIMENSIONS or not numbers(p["size"], DIMENSIONS[kind], True):
            raise ValueError(f"构件尺寸错误 {name}")
        if not numbers(p["at"], 3):
            raise ValueError(f"构件坐标错误 {name}")
        color = data["palette"][p["material"]]
        if not re.fullmatch("[a-z][a-z0-9_]{0,29}", p["material"]):
            raise ValueError("材质键格式错误")
        if not re.fullmatch("[0-9a-fA-F]{6}", color):
            raise ValueError("需要六位十六进制颜色")
        def fmt(values):
            return "(" + ",".join(f"{v:.8f}" for v in values) + ")"
        rgb = fmt(v / 255 for v in bytes.fromhex(color))
        # 每件使用独立材质键，防止批量导出时不同尺寸的网格被错误复用。
        lines.append(f'{name} = {kind}{fmt(p["size"])} | move{fmt(p["at"])} | mat("m{i}",color={rgb})')
    return "\n".join(lines) + "\n"


def read_glb(path):
    raw = path.read_bytes()
    magic, ver, length, size, chunk = struct.unpack_from("<4sIII4s", raw)
    if (magic, ver, length, chunk) != (b"glTF", 2, len(raw), b"JSON"):
        raise ValueError("二进制模型头部错误")
    return json.loads(raw[20:20 + size])


def verify(path, data):
    doc = read_glb(path)
    nodes = {n["name"]: n for n in doc["nodes"]}
    if len(nodes) != len(data["parts"]) or len(nodes) != len(doc["nodes"]):
        raise ValueError("装配节点数量不符")
    for p in data["parts"]:
        node = nodes[p["id"]]
        mesh = doc["meshes"][node["mesh"]]
        pos = mesh["primitives"][0]["attributes"]["POSITION"]
        bounds = doc["accessors"][pos]
        x, y, z = p["at"]
        w, d, h = part_extent(p)
        for k, center, extent in zip(range(3), (x,z,-y), (w,h,d)):
            low, high = (bounds[key][k] + node.get("translation", [0]*3)[k] for key in ("min","max"))
            if abs(high-low-extent) > .0001 or abs((high+low)/2-center) > .0001:
                raise ValueError(f"模型交接尺寸或位置错误 {p['id']}")


def model(data, out):
    source = compile_scene(data)
    data = frame(data)
    out.mkdir(parents=True, exist_ok=True)
    (out/"scene.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    (out/"scene.pipe").write_text(source, encoding="utf8")
    with (out/"sculta.log").open("wb") as log:
        subprocess.run(["node", ROOT/"node_modules/sculta-3d/bin/sculta.mjs", "eval",
                        "--scene", "--out", "source.glb"], cwd=out, input=source.encode(),
                       stdout=log, check=True)
    verify(out/"source.glb", data)
    print(f"已核对 {len(data['parts'])} 个构件", flush=True)
    return data


def website(out, data):
    web = out/"site"
    web.mkdir(exist_ok=True)
    three = ROOT/"node_modules/three"
    for name in ("index.html", "viewer.mjs"):
        shutil.copy(ROOT/"web"/name, web/name)
    for name in ("build/three.module.js", "build/three.core.js", "LICENSE",
                 "examples/jsm/controls/OrbitControls.js", "examples/jsm/loaders/GLTFLoader.js", "examples/jsm/utils/BufferGeometryUtils.js"):
        dest = web/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(three/name, dest)
    shutil.copy(out/"model.glb", web/"model.glb")
    (web/"view.json").write_text(json.dumps(dict(camera=data["camera"], target=data["target"], view=data.get("view","auto"))), encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", type=Path, default=Path("build/scene"))
    parser.add_argument("--model-only", action="store_true")
    parser.add_argument("--blender", help="使用桌面版可执行文件")
    parser.add_argument("--base", type=Path, help="上一版工程，另存到新目录")
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--width", type=int, default=960)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        parser.error("输出目录已有内容，请指定新的 --out 目录")
    if not 1 <= args.samples <= 4096 or not 320 <= args.width <= 8192:
        parser.error("请检查采样数和图像宽度")
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    data = model(data, out)
    if args.model_only:
        return
    script = ROOT/"scripts/refine.py"
    cmd = ([args.blender, "-b", "--factory-startup", "--disable-autoexec",
            "--python-exit-code", "1", "--python", script] if args.blender else [sys.executable, script])
    subprocess.run(cmd + ["--", out, str(args.width), str(args.samples),
                         str(args.base.resolve()) if args.base else ""], check=True)
    names = {n.get("name") for n in read_glb(out/"model.glb")["nodes"]}
    if not names.issuperset(p["id"] for p in data["parts"]):
        raise ValueError("精修输出缺少源构件，请检查隐藏或重命名的物体")
    website(out, data)
    print(f"网页已生成于 {out/'site'}")


if __name__ == "__main__":
    main()
