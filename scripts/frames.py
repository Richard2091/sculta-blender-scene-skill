"""用固定采样间隔提取本地参考帧，只写入新目录。"""
import argparse
import math
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--limit", type=int, default=60)
    args = parser.parse_args()
    if not args.video.is_file():
        parser.error("视频不存在")
    if not math.isfinite(args.interval) or args.interval <= 0 or args.limit <= 0:
        parser.error("间隔和张数必须为正数")
    args.out.mkdir(parents=True, exist_ok=False)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", args.video.resolve(),
                    "-vf", f"fps=1/{args.interval}:start_time=0:round=up,scale='min(1280,iw)':-2",
                    "-frames:v", str(args.limit), "-q:v", "3", args.out/"%05d.jpg"], check=True)
    count = len(list(args.out.glob("*.jpg")))
    if not count:
        raise RuntimeError("没有提取到画面，请确认视频轨道和时长")
    print(f"已提取 {count} 张参考帧")


if __name__ == "__main__":
    main()
