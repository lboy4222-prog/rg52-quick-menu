import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from profile_store import ProfileError, Store

RA = "retroarch64"
PSP = "ppsspp-modern"
OLD = "retroarch32"
SYSTEM = "psx"
GAME = "psx:/roms/psx/Shared Title.cue"
OTHER = "psx:/roms2/psx/Shared Title.cue"
VSYNC = "video.vsync"


def child_write(path, setting):
    Store(path).edit("backend", (RA,), setting, True)


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "profiles"
        self.store = Store(self.root)

    def get(self, backend=RA, system=SYSTEM, game=GAME, **kw):
        return self.store.read().preview(backend, system, game, **kw)["values"]

    def test_preview_has_no_filesystem_side_effect(self):
        self.assertEqual(self.get(), {})
        self.assertFalse(self.root.exists())

    def test_precedence_and_explicit_off(self):
        self.assertEqual(self.get(defaults={VSYNC: False})[VSYNC]["source"], "backend_default")
        scopes = [("global", (), True), ("backend", (RA,), False),
                  ("system", (RA, SYSTEM), True), ("game", (RA, SYSTEM, GAME), False)]
        for scope, ids, value in scopes:
            self.store.edit(scope, ids, VSYNC, value)
            self.assertEqual(self.get(defaults={VSYNC: False})[VSYNC],
                             {"value": value, "source": scope, "applies": "next_launch"})
        self.assertEqual(self.get(session={VSYNC: True})[VSYNC]["source"], "session")
        self.assertFalse(self.get()[VSYNC]["value"])
        self.store.edit("game", (RA, SYSTEM, GAME), VSYNC, remove=True)
        self.assertTrue(self.get()[VSYNC]["value"])
        self.assertEqual(self.get()[VSYNC]["source"], "system")

    def test_stable_identity_and_volume(self):
        self.store.edit("game", (RA, SYSTEM, GAME), VSYNC, False)
        self.assertIn(VSYNC, self.get())
        self.assertEqual(self.get(game=OTHER), {})
        self.assertEqual(self.get(system="ports"), {})

    def test_non_ascii_and_punctuation(self):
        game = "psx:/media/Test:卡/Disc [2].cue"
        self.store.edit("game", (RA, SYSTEM, game), VSYNC, True)
        self.assertEqual(self.get(game=game)[VSYNC]["source"], "game")

    def test_applicability_and_unsupported_backend(self):
        self.store.edit("global", (), VSYNC, True)
        self.store.edit("global", (), "psp.internal_scale", 2)
        self.assertEqual(set(self.get()), {VSYNC})
        self.assertEqual(set(self.get(backend=PSP)), {"psp.internal_scale"})
        with self.assertRaises(ProfileError):
            self.get(backend=OLD)
        with self.assertRaises(ProfileError):
            self.get(backend=PSP, session={VSYNC: False})

    def test_invalid_data_rejected_before_store_exists(self):
        for key, value in [(VSYNC, 1), ("psp.internal_scale", True),
                           ("psp.internal_scale", 3), ("hardware.gpu_clock", 900)]:
            with self.subTest(key=key, value=value), self.assertRaises(ProfileError):
                self.store.edit("global", (), key, value)
        with self.assertRaises(ProfileError):
            self.store.edit("backend", (PSP,), VSYNC, True)
        self.assertFalse(self.root.exists())

    def test_malformed_session_and_defaults(self):
        for kw in [{"defaults": []}, {"session": False}, {"session": {"other": None}}]:
            with self.subTest(kw=kw), self.assertRaises(ProfileError):
                self.get(**kw)

    def test_partial_write_recovery(self):
        self.store.edit("global", (), VSYNC, True)
        self.store.edit("global", (), VSYNC, False)
        self.store.primary.write_bytes(b'{"version":1,')
        result = self.store.read().preview(RA, SYSTEM, GAME)
        self.assertTrue(result["values"][VSYNC]["value"])
        self.assertIn("last good", result["warning"])
        self.assertEqual(self.store.primary.read_bytes(), b'{"version":1,')
        self.store.edit("global", (), VSYNC, False)
        self.assertIsNone(self.store.read().warning)

    def test_interrupted_atomic_replace_keeps_prior_primary(self):
        self.store.edit("global", (), VSYNC, True)
        real_replace = os.replace
        def interrupt(source, target):
            if target == self.store.primary:
                raise OSError("simulated interruption")
            real_replace(source, target)
        with patch("profile_store.os.replace", side_effect=interrupt), self.assertRaises(OSError):
            self.store.edit("global", (), VSYNC, False)
        self.assertTrue(self.get()[VSYNC]["value"])
        self.assertEqual(list(self.root.glob(".profiles-*")), [])

    def test_future_version_is_never_overwritten(self):
        self.store.edit("global", (), VSYNC, True)
        future = b'{"version":2,"unknown":{}}'
        self.store.primary.write_bytes(future)
        with self.assertRaisesRegex(ProfileError, "unsupported profile schema version"):
            self.store.edit("global", (), VSYNC, False)
        self.assertEqual(self.store.primary.read_bytes(), future)

    def test_unsafe_files_not_read(self):
        self.store.edit("global", (), VSYNC, True)
        self.store.primary.chmod(0o644)
        self.assertIn("last good", self.store.read().warning)
        self.store.primary.unlink()
        outside = self.root.parent / "outside.json"
        outside.write_text(json.dumps({"version": 19, "layers": {}}))
        self.store.primary.symlink_to(outside)
        self.assertIn("last good", self.store.read().warning)
        self.assertIn('"version": 19', outside.read_text())

    def test_existing_unreadable_profiles_are_not_silently_replaced(self):
        self.root.mkdir(mode=0o700)
        self.store.primary.write_bytes(b"corrupt")
        self.store.primary.chmod(0o600)
        with self.assertRaisesRegex(ProfileError, "no recovery copy"):
            self.store.edit("global", (), VSYNC, True)
        self.assertEqual(self.store.primary.read_bytes(), b"corrupt")

    def test_concurrent_edits_do_not_lose_settings(self):
        jobs = [multiprocessing.Process(target=child_write, args=(self.root, key))
                for key in (VSYNC, "video.filtering", "video.integer_scale")]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join(5)
            self.assertEqual(job.exitcode, 0)
        self.assertEqual(len(self.get()), 3)
        self.assertEqual(self.store.primary.stat().st_mode & 0o777, 0o600)

    def test_cli_smoke(self):
        cmd = [sys.executable, str(Path(__file__).with_name("profile_store.py")), "--store", str(self.root)]
        subprocess.run([*cmd, "set", "backend", VSYNC, "false", "--backend", RA], check=True)
        result = subprocess.run([*cmd, "preview", RA, SYSTEM, GAME], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["values"][VSYNC]["value"], False)
        subprocess.run([*cmd, "inherit", "backend", VSYNC, "--backend", RA], check=True)
        self.assertEqual(self.get(), {})


if __name__ == "__main__":
    unittest.main()
