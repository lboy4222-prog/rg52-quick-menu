from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from performance_adapters import plan_ppsspp, plan_retroarch
from profile_store import ProfileError, Store

RA = ("retroarch64", "gba", "gba:/roms/gba/Trial's game.gba")
PSP = ("ppsspp-modern", "ppsspp", "ppsspp:/roms/psp/Trial.iso")
FILTER = "video.filtering"
SCALE = "video.integer_scale"
PSP_SCALE = "psp.internal_scale"


class SavedGameProfiles(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "profiles"
        self.store = Store(self.path)

    def cli(self, *argv):
        run = subprocess.run([sys.executable, str(Path(__file__).with_name("profile_store.py")),
                              "--store", str(self.path), *argv],
                             check=True, capture_output=True, text=True)
        return json.loads(run.stdout)

    def test_form_roundtrip_and_read_only_next_launch(self):
        self.store.edit("system", RA[:2], FILTER, True)
        self.store.apply_game(*RA, {FILTER: False, SCALE: True})
        before = self.store.primary.read_bytes()
        form = self.cli("read-game", *RA)
        self.assertEqual(form["saved"], {FILTER: False, SCALE: True})
        self.assertEqual(form["next_launch"]["values"][FILTER]["source"], "game")
        plan = plan_retroarch(form["next_launch"], managed_path="/tmp/perf.cfg")
        self.assertEqual(plan["managed_fragment"],
                         'video_smooth = "false"\nvideo_scale_integer = "true"\n')
        self.assertEqual(self.store.primary.read_bytes(), before)
        other = Store(self.path).read_game(*RA[:2], "gba:/roms2/gba/Trial's game.gba")
        self.assertEqual(other["saved"], {})
        self.assertTrue(other["next_launch"]["values"][FILTER]["value"])

    def test_inherit_reveals_lower_layer_and_preserves_other_keys(self):
        self.store.edit("backend", (RA[0],), FILTER, True)
        self.store.apply_game(*RA, {FILTER: False, SCALE: True})
        result = self.cli("apply-game", *RA, json.dumps({FILTER: None}))
        self.assertEqual(result["saved"], {SCALE: True})
        self.assertEqual(result["next_launch"]["values"][FILTER],
                         {"value": True, "source": "backend", "applies": "next_launch"})

    def test_invalid_form_never_partially_writes(self):
        self.store.apply_game(*RA, {FILTER: False, SCALE: False})
        before = self.store.primary.read_bytes(), self.store.backup.read_bytes()
        for change in ({FILTER: True, SCALE: 1}, {FILTER: True, PSP_SCALE: None}, {}):
            with self.subTest(change=change), self.assertRaises(ProfileError):
                self.store.apply_game(*RA, change)
            self.assertEqual((self.store.primary.read_bytes(), self.store.backup.read_bytes()), before)

    def test_recovery_uses_whole_previous_submission(self):
        self.store.apply_game(*RA, {FILTER: False, SCALE: True})
        self.store.apply_game(*RA, {FILTER: True, SCALE: False})
        self.store.primary.write_bytes(b"bad")
        result = Store(self.path).read_game(*RA)
        self.assertEqual(result["saved"], {FILTER: False, SCALE: True})
        self.assertIsNotNone(result["next_launch"]["warning"])

    def test_saved_psp_value_is_used_only_in_next_launch_plan(self):
        result = self.cli("apply-game", *PSP, json.dumps({PSP_SCALE: 1}))
        self.assertEqual(result["saved"], {PSP_SCALE: 1})
        fixture = "[Graphics]\nInternalResolution = 2\n"
        plan = plan_ppsspp(Store(self.path).read_game(*PSP)["next_launch"], disc_id="ULUS10251",
                           existing_ini=fixture)
        self.assertEqual(plan["proposed_ini"], "[Graphics]\nInternalResolution = 1\n")
        self.assertFalse((self.path / plan["filename"]).exists())


if __name__ == "__main__":
    unittest.main()
