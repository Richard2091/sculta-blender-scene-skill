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

    def test_auto_frame_sphere(self):
        del self.data["camera"], self.data["target"]
        self.data["parts"] = [dict(id="ball", at=[5,1,-2], size=[.012], shape="sphere", material="oak")]
        framed = model(self.data,self.work)
        self.assertEqual(framed["view"], "orbit")
        self.assertEqual(framed["target"], [5,1,-2])
        self.assertGreater(framed["camera"][0],5.012)

    def test_view_contract(self):
        self.data["view"]="walk"
        compile_scene(self.data)
        del self.data["target"]
        with self.assertRaises(ValueError):
            compile_scene(self.data)
        del self.data["camera"]
        with self.assertRaises(ValueError):
            compile_scene(self.data)
        self.data["view"]="unknown"
        with self.assertRaises(ValueError):
            compile_scene(self.data)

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
            for file in ("model.blend","preview.png","site/model.glb","site/index.html",
                         "site/build/three.core.js","site/examples/jsm/controls/OrbitControls.js","site/examples/jsm/utils/BufferGeometryUtils.js"):
                self.assertGreater((dest/file).stat().st_size,0)
            return json.loads((dest/"sync.json").read_text(encoding="utf8"))
        self.assertEqual(run("a")["新增"],["a1","a2"])
        self.data["parts"][0]["size"][0]=.8
        self.data["parts"].append(dict(id="ball",at=[0,0,2],shape="sphere",size=[.15],material="oak"))
        del self.data["camera"], self.data["target"]
        report=run("b","--base",self.work/"a/model.blend")
        self.assertEqual(report["新增"],["ball"])
        self.assertEqual(json.loads((self.work/"b/site/view.json").read_text())["view"],"orbit")
        self.assertEqual(report["沿用"],["a2"])
        self.assertEqual(report["更新"],["a1"])
