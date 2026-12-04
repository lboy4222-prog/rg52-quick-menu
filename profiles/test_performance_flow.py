from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from performance_adapters import plan_ppsspp, plan_retroarch
from performance_flow import GameTarget, LaunchRequest, PerformancePage, RequestCleanExit, RestartConfirmation, Step
from profile_store import ProfileError, Store


class PerformanceLifecycle(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "profiles")
        self.target = GameTarget("retroarch64", "gba", "gba:/roms/gba/demo.gba")

    def active(self):
        page = PerformancePage(self.store, self.target, active_session_id="game-session-1")
        page.stage("video.filtering", True)
        return page

    def permit(self, page):
        return page.confirm_restart(observed_target=self.target, observed_session_id="game-session-1",
                                    clean_exit_available=True)

    def finish(self, page, **changes):
        args = {"exited_session_id": "game-session-1", "exit_code": 0, "frontend_ready": True, "game_active": False}
        return page.clean_exit_finished(**(args | changes))

    def test_separate_page_builds_launch_snapshot_from_saved_profile_and_edits(self):
        self.store.edit("backend", ("retroarch64",), "video.integer_scale", True)
        page = PerformancePage(self.store, self.target)
        self.assertEqual(page.route, "performance")
        page.stage("video.filtering", False)
        request = page.apply()
        self.assertIsInstance(request, LaunchRequest)
        self.assertEqual(request.target, self.target)
        self.assertEqual(plan_retroarch(request.preview(), managed_path="/tmp/profile.cfg")["managed_fragment"],
                         'video_smooth = "false"\nvideo_scale_integer = "true"\n')
        with self.assertRaises(ProfileError):
            page.apply()

    def test_in_game_apply_only_prompts_and_decline_keeps_game(self):
        page = self.active()
        prompt = page.apply()
        self.assertIsInstance(prompt, RestartConfirmation)
        self.assertEqual(prompt.active_session_id, "game-session-1")
        self.assertFalse(self.store.directory.exists())
        page.cancel_restart()
        self.assertEqual(page.step, Step.EDITING)
        self.assertTrue(page.preview()["values"]["video.filtering"]["value"])
        self.assertFalse(self.store.directory.exists())

    def test_no_restart_if_target_session_changed_or_exit_unavailable(self):
        for changed in ({"observed_session_id": "other"}, {"clean_exit_available": False},
                        {"observed_target": GameTarget("retroarch64", "gba", "gba:/other.gba")}):
            with self.subTest(changed=changed):
                page = self.active()
                page.apply()
                with self.assertRaises(ProfileError):
                    page.confirm_restart(**({"observed_target": self.target, "observed_session_id": "game-session-1",
                                             "clean_exit_available": True} | changed))
                self.assertEqual(page.step, Step.EDITING)
                self.assertFalse(self.store.directory.exists())

    def test_confirm_exit_no_launch_until_matching_clean_exit_and_ready_frontend(self):
        page = self.active()
        page.apply()
        self.assertIsInstance(self.permit(page), RequestCleanExit)
        self.assertIsNone(self.finish(page, exited_session_id="unrelated"))
        self.assertIsNone(self.finish(page, frontend_ready=False))
        self.assertEqual(page.step, Step.WAITING_FOR_EXIT)
        launch = self.finish(page)
        self.assertEqual(launch.target, self.target)
        self.assertEqual(launch.settings, (("video.filtering", True, "session"),))
        with self.assertRaises(ProfileError):
            self.finish(page)

    def test_failed_exit_or_new_game_never_restarts(self):
        for changes in ({"exit_code": -11}, {"exit_code": False}, {"game_active": True}):
            with self.subTest(changes=changes):
                page = self.active()
                page.apply()
                self.permit(page)
                self.assertIsNone(self.finish(page, **changes))
                self.assertEqual(page.step, Step.FINISHED)

    def test_ppsspp_only_at_launch(self):
        page = PerformancePage(self.store, GameTarget("ppsspp-modern", "psp", "psp:/roms/demo.iso"))
        with self.assertRaises(ProfileError):
            page.stage("video.vsync", False)
        page.stage("psp.internal_scale", 2)
        snapshot = page.apply()
        self.assertEqual(plan_ppsspp(snapshot.preview(), disc_id="ULUS10251")["proposed_ini"],
                         "[Graphics]\nInternalResolution = 2\n")
        self.assertFalse(self.store.directory.exists())

    def test_apply_freezes_saved_profile_at_confirmed_session_boundary(self):
        self.store.edit("backend", ("retroarch64",), "video.integer_scale", False)
        page = self.active()
        page.apply()
        self.store.edit("backend", ("retroarch64",), "video.integer_scale", True)
        self.permit(page)
        self.assertIn(("video.integer_scale", False, "backend"), self.finish(page).settings)


if __name__ == "__main__":
    unittest.main()
