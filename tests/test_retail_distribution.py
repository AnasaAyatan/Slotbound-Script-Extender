"""Package and install the retail preview without Steam or a real game."""
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import build_player, build_retail_player

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("sbse_installer", ROOT/"packaging/install_retail.py")
installer=importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class RetailDistributionTests(unittest.TestCase):
    def unpack(self, root, wheel=None):
        name,data=build_retail_player.build(wheel)
        self.assertEqual((name,data),build_retail_player.build(wheel))
        with ZipFile(BytesIO(data)) as bundle:
            bundle.extractall(root)
        return root/name

    def test_native_only_package_is_installable_and_has_runtime(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            extracted=self.unpack(root/"extract")
            name,files,sums=installer.verify(extracted)
            self.assertIn("tools/Recover-SBSERetail.ps1",files)
            self.assertIn("src/manager/settings_dialog.py",files)
            self.assertIn("src/manager/steam_autoload.py",files)
            self.assertIn("sdk/slotbound/retail/autoload_guard.lua",files)
            self.assertNotIn("vendor/lupa/lua51.cp313-win_amd64.pyd",files)
            self.assertTrue(name.endswith("-native-only"))
            self.assertEqual(name, "SBSE-0.3.0-windows-x64-native-only")
            self.assertIn("docs/user-guide.md", files)
            self.assertIn("--launch", (extracted/"Install-SBSE.cmd").read_text())
            dest=installer.install(extracted,root/"app")
            self.assertEqual(installer.verify(dest)[2],sums)
            self.assertEqual(installer.install(extracted,root/"app"),dest)
            # Verify that the installed native bundle is actually constructible
            # using only files inside the extracted package, not the checkout.
            script = """
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from tools.prepare_retail import build_observer
from src.manager.controller import Manager
from src.runtime.game_export import add_quartermaster,add_metrics,add_starter,add_cheats
from src.runtime.package_runner import review
m=Manager(Path(sys.argv[1])/'state')
for add in (add_starter,add_metrics,add_quartermaster,add_cheats): add(m)
summary,payload=review(m,'luajit21')
assert len(payload['packages'])==4
assert b'register_cheat' in build_observer('fixture',Path(sys.argv[1])/'evidence.txt',payload['packages'])
assert b'["direct_cheats"]=true' in build_observer('fixture',Path(sys.argv[1])/'evidence.txt',payload['packages'],direct_save_dir=Path(sys.argv[1])/'save')
from src.manager.retail_runs import RetailRuns
assert RetailRuns(m.root)
from src.manager.steam_autoload import SteamAutoload
assert SteamAutoload(m.root).status()["status"] == "Not installed"
"""
            result=subprocess.run([sys.executable,"-I","-B","-c",script,str(root)],cwd=dest,
                capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(installer.verify(dest)[2],sums)

    def test_stable_and_legacy_package_names(self):
        for name in ("SBSE-0.3.0-windows-x64", "SBSE-0.3.0-windows-x64-native-only",
                     "SBSE-0.3.0-rc.1-windows-x64-native-only",
                     "SBSE-0.3.0-retail-preview.7-windows-x64"):
            with self.subTest(name=name):
                self.assertIsNotNone(installer.PACKAGE.fullmatch(name))
        for name in ("SBSE-0.3.0-beta-windows-x64", "SBSE-0.3.0-windows-arm64",
                     "SBSE-0.3.0-windows-x64-extra"):
            with self.subTest(name=name):
                self.assertIsNone(installer.PACKAGE.fullmatch(name))

    def test_modified_or_extra_files_are_rejected_without_replacing_install(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=self.unpack(root/"source")
            target=installer.install(source,root/"app")
            (source/"start.py").write_text("modified")
            with self.assertRaisesRegex(ValueError,"checksum mismatch"):
                installer.install(source,root/"other")
            self.assertFalse((root/"other").exists())
            (target/"extra.py").write_text("unreviewed")
            with self.assertRaisesRegex(ValueError,"unexpected files"):
                installer.verify(target)

    def test_pinned_wheel_variant(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wheel=root/"fake.whl"
            with ZipFile(wheel,"w") as bundle:
                for path in ("lupa/__init__.py","lupa/version.py","lupa/lua51.cp313-win_amd64.pyd",
                             "lupa-2.6.dist-info/licenses/LICENSE.txt"):
                    bundle.writestr(path,b"fixture")
            with self.assertRaisesRegex(ValueError,"official lupa"):
                build_retail_player.build(wheel)
            with patch.object(build_player,"WHEEL_SHA",sha256(wheel.read_bytes()).hexdigest()):
                source=self.unpack(root/"source",wheel)
                name,files,_=installer.verify(source)
                self.assertFalse(name.endswith("-native-only"))
                self.assertIn("vendor/lupa/lua51.cp313-win_amd64.pyd",files)
                self.assertTrue(json.loads((source/"RETAIL-PACKAGE.json").read_text())["bundle_lua51"])


if __name__=="__main__":
    unittest.main()
