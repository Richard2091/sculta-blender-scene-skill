import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.scene import ROOT, compile_scene, model, verify


class Contract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.data = dict(camera=[0,-2,1], target=[0,0,.5], palette={"oak":"ab8964"},
                         parts=[dict(id="a1", at=[0,0,.5], size=[1,.3,1], material="oak"),
                                dict(id="a2", at=[1,0,.3], size=[.2,.6], shape="cyl", material="oak")])

    def test_duplicate(self):
        self.data["parts"][1]["id"]="a1"
        with self.assertRaises(ValueError):
            compile_scene(self.data)

    def test_negative(self):
        self.data["parts"][0]["size"][0]=-1
        with self.assertRaises(ValueError):
            compile_scene(self.data)

    def test_invalid_input(self):
        self.data["parts"][0]["id"]="x) | move(1,2,3)"
        with self.assertRaises(ValueError):
            compile_scene(self.data)

    def test_glb_bounds(self):
        model(self.data,self.work)
        self.data["parts"][0]["at"][1]=1
        with self.assertRaises(ValueError):
            verify(self.work/"source.glb",self.data)

    @unittest.skipUnless(os.environ.get("TEST_BLENDER")=="1","按需运行精修测试")
    def test_incremental(self):
        path=self.work/"input.json"
        def run(name,*args):
            path.write_text(json.dumps(self.data),encoding="utf8")
            dest=self.work/name
            subprocess.run([sys.executable,ROOT/"scripts/scene.py",path,"--out",dest,
                            "--width","320","--samples","1",*args],check=True,stdout=subprocess.DEVNULL)
            for file in ("room.blend","preview.png","site/room.glb","site/index.html",
                         "site/build/three.core.js","site/examples/jsm/utils/BufferGeometryUtils.js"):
                self.assertGreater((dest/file).stat().st_size,0)
            return json.loads((dest/"sync.json").read_text(encoding="utf8"))
        self.assertEqual(run("a")["新增"],["a1","a2"])
        self.data["parts"][0]["size"][0]=.8
        report=run("b","--base",self.work/"a/room.blend")
        self.assertEqual(report["沿用"],["a2"])
        self.assertEqual(report["更新"],["a1"])
