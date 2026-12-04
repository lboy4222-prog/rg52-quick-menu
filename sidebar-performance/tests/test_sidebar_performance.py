from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sidebar_performance import Menu, route
from profile_store import Store


def record(backend="retroarch64", system="gba", emulator="retroarch", core="mgba_rumble"):
    return {"schema_version": 1, "state": "command_running",
            "session_id": "89ebb6a2-0547-44a5-b94a-9aa12851fc30", "boot_id": "boot",
            "performance_profile": backend, "source_system": system, "emulator": emulator,
            "core": core, "game_identity": system + ":/roms/title with spaces", "frontend_pid": 42}


class SidebarTest(unittest.TestCase):
    def test_opening_menu_has_direct_sliders_and_no_settings_tab(self):
        from types import SimpleNamespace
        menu = Menu.open(None, None, None, True,
                         native_controls=SimpleNamespace(title="Native menu"),
                         system_levels=SimpleNamespace(get=lambda _: 50),
                         diagnostics=lambda: {}, battery=lambda: {})
        self.assertEqual(menu.rows(), [
            "BACK TO GAME", "PERFORMANCE", "EXIT GAME", "CONTROLS",
            "SYSTEM TOOLS", "POWER", "BRIGHTNESS", "VOLUME",
        ])

    def test_backend_and_session_gate(self):
        self.assertEqual(route(record())[:2], ("retroarch64", "gba"))
        self.assertEqual(route(record("ppsspp-modern", "ppsspp", "standalone", ""))[:2],
                         ("ppsspp-modern", "ppsspp"))
        for bad in (
            {"performance_profile": ""},
            {"source_system": "ports", "emulator": ""},
            {"state": "frontend"},
            {"session_id": "old"},
            {"emulator": "standalone"},
            {"game_identity": "gba:relative"},
        ):
            with self.subTest(**bad):
                self.assertIsNone(route({**record(), **bad}))

    def test_apply_uses_same_store_as_next_launch(self):
        for hit, controls in (
            (record(), ["video.filtering", "video.integer_scale"]),
            (record("ppsspp-modern", "ppsspp", "standalone", ""), ["psp.internal_scale", "psp.texture_filtering"]),
        ):
            with self.subTest(emulator=hit["emulator"]), tempfile.TemporaryDirectory() as directory:
                backend, system, game = route(hit)
                store = Store(Path(directory) / "profiles")
                saves = []
                menu = Menu.open(backend, lambda: store.read_game(backend, system, game)["saved"],
                                 lambda fields: (saves.append(fields), store.apply_game(backend, system, game, fields)),
                                 can_exit=True)
                menu.handle("down")
                menu.handle("accept")
                menu.handle("right")
                for _ in controls:
                    menu.handle("down")
                self.assertIsNone(menu.handle("accept"))  # Apply saves but does not exit.
                self.assertEqual(menu.page, "confirm")
                self.assertEqual(len(saves), 1)
                self.assertEqual(menu.handle("accept"), "close")  # Default is Keep Playing.
                found = store.read_game(backend, system, game)["next_launch"]["values"]
                self.assertEqual(found[controls[0]]["value"], False if system == "gba" else 1)
                self.assertEqual(store.read_game(backend, system, game + " other")["saved"], {})
                menu.handle("down")
                self.assertEqual(menu.handle("accept"), "exit")  # Delegate to existing quit action.

    def test_cancel_does_not_save_and_unsupported_ports_keep_menu(self):
        calls = []
        menu = Menu.open("retroarch64", lambda: {}, calls.append, True)
        for action in ("down", "accept", "right", "back", "back"):
            menu.handle(action)
        self.assertEqual(calls, [])
        ports = Menu.open(None, None, None, True)
        ports.handle("down")
        ports.handle("accept")
        self.assertEqual(ports.rows(), ["BACK"])
        self.assertEqual(ports.hint(), "NO SUPPORTED SETTINGS")
        ports.handle("back")
        ports.handle("down")
        self.assertEqual(ports.handle("accept"), "exit")

    def test_failed_save_never_exits(self):
        def fail(_):
            raise ValueError("session changed")
        menu = Menu.open("ppsspp-modern", lambda: {}, fail, True)
        for action in ("down", "accept", "down", "down", "accept"):
            self.assertIsNone(menu.handle(action))
        self.assertEqual(menu.hint(), "COULD NOT SAVE")
        self.assertEqual(menu.page, "performance")

    def test_normal_mode_without_quit_keeps_apply_available(self):
        calls = []
        menu = Menu.open("ppsspp-modern", lambda: {}, calls.append, False)
        for action in ("down", "accept", "right", "down", "down", "accept"):
            self.assertIsNone(menu.handle(action))
        self.assertEqual(calls, [{"psp.internal_scale": 1, "psp.texture_filtering": None}])
        self.assertEqual(menu.rows(), ["RENDER SCALE", "FILTERING", "APPLY", "BACK"])
        self.assertEqual(menu.hint(), "SAVED - USE GAME EXIT")

    def test_ppsspp_native_filter_edit_preserves_other_settings(self):
        from performance_adapters import plan_ppsspp
        baseline = "; title\r\n[Graphics]\r\nTextureFiltering = 1\r\nFrameSkip = 0\r\n[ControlMapping]\r\nCross = 1\r\n"
        view = {"mode": "preview_only", "values": {"psp.texture_filtering": {
            "value": 2, "source": "game", "applies": "next_launch"}}}
        proposed = plan_ppsspp(view, disc_id="ULUS10251", existing_ini=baseline)["proposed_ini"]
        self.assertEqual(proposed, baseline.replace("TextureFiltering = 1", "TextureFiltering = 2"))
        view["values"].clear()
        self.assertIsNone(plan_ppsspp(view, disc_id="ULUS10251", existing_ini=baseline)["proposed_ini"])

    def test_confirm_routes_existing_quit_and_checks_readiness(self):
        import io
        from launch_quit import request_quit

        class Running:
            stdin = io.BytesIO()

            @staticmethod
            def poll():
                return None

        child = Running()
        self.assertFalse(request_quit(child, "ra", lambda: False, lambda: True, pause=lambda _: None))
        self.assertEqual(child.stdin.getvalue(), b"GET_STATUS\n")
        child.stdin = io.BytesIO()
        self.assertTrue(request_quit(child, "ra", lambda: True, lambda: True, pause=lambda _: None))
        self.assertEqual(child.stdin.getvalue(), b"GET_STATUS\nQUIT\nQUIT\n")
        calls = []
        self.assertFalse(request_quit(child, "psp", lambda: calls.append("QUIT"), lambda: False))
        self.assertEqual(calls, [])
        self.assertTrue(request_quit(child, "psp", lambda: calls.append("QUIT") or True, lambda: True))
        self.assertEqual(calls, ["QUIT"])
        self.assertTrue(request_quit(child, "port", lambda: calls.append("PORT QUIT") or True, lambda: True))
        self.assertEqual(calls, ["QUIT", "PORT QUIT"])

    def test_common_mode_round_trips_for_any_title_and_backend(self):
        for system, emulator in (("gba", "retroarch"), ("ports", ""), ("ppsspp", "standalone"),
                                 ("psx", "retroarch32"), ("love2d", ""), ("dreamcast", "flycast")):
            with self.subTest(system=system), tempfile.TemporaryDirectory() as directory:
                hit = record("launch", system, emulator, "")
                backend, _, game = route(hit)
                store = Store(Path(directory) / "profiles")
                menu = Menu.open(backend, lambda: store.read_game(backend, system, game)["saved"],
                                 lambda patch: store.apply_game(backend, system, game, patch),
                                 can_exit=False, common=True)
                for action in ("down", "accept", "right", "right", "down", "accept"):
                    menu.handle(action)
                for target in ("launch", "retroarch64", "ppsspp-modern"):
                    self.assertEqual(store.read_game(target, system, game)["saved"]["launch.governor"], "performance")
                self.assertEqual(store.read_game("launch", system, game + " other")["saved"], {})
                store.apply_game("retroarch64", system, game, {"launch.governor": None})
                self.assertEqual(store.read_game("launch", system, game)["saved"], {})
