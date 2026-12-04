import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from performance_adapters import plan_ppsspp, plan_retroarch
from profile_store import ProfileError, Store

RA = "retroarch64"
PSP = "ppsspp-modern"
VSYNC = "video.vsync"
FILTER = "video.filtering"
INT_SCALE = "video.integer_scale"
PSP_SCALE = "psp.internal_scale"
PATH = "/run/user/1000/rg52/managed video.cfg"


def preview(backend, values=None, defaults=None):
    from profile_store import Profiles
    return Profiles({}).preview(backend, "psx" if backend == RA else "psp", "source:/roms/demo",
                                session=values, defaults=defaults)


class RetroArchFixtures(unittest.TestCase):
    def test_managed_fragment_preserves_existing_append(self):
        plan = plan_retroarch(preview(RA, {VSYNC: False, FILTER: True, INT_SCALE: False}),
                              existing_append="/opt/stock one.cfg|/opt/controller.cfg", managed_path=PATH)
        self.assertEqual(plan["argv"], ["--appendconfig", "/opt/stock one.cfg|/opt/controller.cfg|" + PATH])
        self.assertEqual(plan["managed_fragment"], 'video_vsync = "false"\nvideo_smooth = "true"\n'
                         'video_scale_integer = "false"\n')

    def test_defaults_remain_emulator_owned(self):
        plan = plan_retroarch(preview(RA, defaults={VSYNC: True}), existing_append="/opt/controller.cfg")
        self.assertIsNone(plan["managed_fragment"])
        self.assertEqual(plan["argv"], ["--appendconfig", "/opt/controller.cfg"])
        self.assertEqual(plan["expected_from_fixtures"], {})

    def test_native_core_directory_title_order(self):
        plan = plan_retroarch(preview(RA, {VSYNC: True, FILTER: False}), managed_path=PATH,
                              native_layers=('video_vsync = "false"',
                                             'video_vsync = true # directory\nvideo_smooth = true',
                                             'video_vsync = false\nsavefile_directory = "/protected"'))
        expected = plan["expected_from_fixtures"]
        self.assertEqual(expected["video_vsync"], {"requested": True, "effective": False, "source": "native_fixture_3"})
        self.assertEqual(expected["video_smooth"]["source"], "native_fixture_2")
        self.assertNotIn("savefile", plan["managed_fragment"])

    def test_opaque_include_and_duplicate_are_not_reported_as_effective(self):
        for text in ('#include "/missing/config.cfg"', "video_vsync = maybe",
                     'video_vsync = true\nvideo_vsync = false'):
            with self.subTest(text=text):
                row = plan_retroarch(preview(RA, {VSYNC: True}), managed_path=PATH,
                                     native_layers=(text,))["expected_from_fixtures"]["video_vsync"]
                self.assertIsNone(row["effective"])
                self.assertEqual(row["source"], "unresolved_native_fixture")

    def test_invalid_path_composition(self):
        for existing in ("relative.cfg", "/one.cfg||/two.cfg", PATH, "/" + "x" * 1024,
                         "/one.cfg\n/two.cfg"):
            with self.subTest(existing=existing), self.assertRaises(ProfileError):
                plan_retroarch(preview(RA, {VSYNC: True}), managed_path=PATH, existing_append=existing)
        for bad in (None, "relative.cfg", "/bad|split.cfg"):
            with self.subTest(bad=bad), self.assertRaises(ProfileError):
                plan_retroarch(preview(RA, {VSYNC: True}), managed_path=bad)

    def test_cross_backend_or_bad_types_rejected(self):
        for bad in (preview(PSP, {PSP_SCALE: 2}),
                    {"mode": "preview_only", "values": {VSYNC: {"value": 1, "source": "session",
                                                               "applies": "next_launch"}}}):
            with self.assertRaises(ProfileError):
                plan_retroarch(bad, managed_path=PATH)


class PPSSPPFixtures(unittest.TestCase):
    def test_config_patches_only_internal_resolution(self):
        ini = ("\ufeff# custom\r\n[gRaPhIcS] # title settings\r\n"
               "  InternalResolution  =  1 # 1x panel\r\nFrameSkip = 0\r\n"
               "[ControlMapping]\r\nCross = 10-97\r\n[SystemParam]\r\nNickName = player")
        plan = plan_ppsspp(preview(PSP, {PSP_SCALE: 2}), disc_id="ULUS10566", existing_ini=ini)
        self.assertEqual(plan["filename"], "ULUS10566_ppsspp.ini")
        self.assertEqual(plan["proposed_ini"], ini.replace("1 # 1x", "2 # 1x"))
        self.assertIsNone(plan_ppsspp(preview(PSP, {PSP_SCALE: 2}), disc_id="ULUS10566",
                                    existing_ini=plan["proposed_ini"])["proposed_ini"])

    def test_inserts_only_into_graphics_or_adds_section(self):
        self.assertEqual(plan_ppsspp(preview(PSP, {PSP_SCALE: 1}), disc_id="ULUS10566",
                                      existing_ini="[Graphics]\nFrameSkip = 0\n[Audio]\n")
                         ["proposed_ini"], "[Graphics]\nFrameSkip = 0\nInternalResolution = 1\n[Audio]\n")
        self.assertEqual(plan_ppsspp(preview(PSP, {PSP_SCALE: 1}), disc_id="ULUS10566",
                                      existing_ini="[ControlMapping]\nCross = 10-97")
                         ["proposed_ini"], "[ControlMapping]\nCross = 10-97\n[Graphics]\nInternalResolution = 1\n")

    def test_inherit_does_not_rewrite_native_graphics(self):
        plan = plan_ppsspp(preview(PSP, defaults={PSP_SCALE: 1}), disc_id="ULUS10566",
                           existing_ini="[Graphics]\nInternalResolution = 3\n")
        self.assertIsNone(plan["proposed_ini"])
        self.assertIsNone(plan["internal_scale"])

    def test_refuses_invalid_or_ambiguous_native_configs(self):
        for bad in ("[Graphics]\nInternalResolution = bad\n",
                    "[Graphics]\nInternalResolution = 2\nInternalResolution = 3\n",
                    "[Graphics]\n[graphics]\n", "[ Graphics ]\n", " [Graphics]\n",
                    "[Graphics]\rFrameSkip = 0", "[Graphics]\r\nFrameSkip = 0\n",
                    "[Graphics\n", "\ufeff\ufeff[Graphics]\n"):
            with self.subTest(bad=bad), self.assertRaises(ProfileError):
                plan_ppsspp(preview(PSP, {PSP_SCALE: 1}), disc_id="ULUS10566", existing_ini=bad)
        with self.assertRaises(ProfileError):
            plan_ppsspp(preview(PSP, {PSP_SCALE: 1}), disc_id="../game")


class AdapterCli(unittest.TestCase):
    def test_real_profile_to_json_plan_leaves_fixture_and_settings_untouched(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            store = root / "profiles"
            fixture = root / "ULUS10566_ppsspp.ini"
            untouched = b"\xef\xbb\xbf[Graphics]\r\nInternalResolution = 1\r\n"
            fixture.write_bytes(untouched)
            game = "psp:/roms/psp/a.iso"
            Store(store).edit("game", (PSP, "psp", game), PSP_SCALE, 2)
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("performance_adapters.py")),
                 "--store", str(store), "--system", "psp", "--game", game, PSP, "--disc-id", "ULUS10566",
                 "--existing-ini", str(fixture)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["proposed_ini"], untouched.decode().replace("1\r\n", "2\r\n"))
            self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, before)


if __name__ == "__main__":
    unittest.main()
