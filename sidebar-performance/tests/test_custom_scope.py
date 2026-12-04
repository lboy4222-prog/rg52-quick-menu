from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scope_control import active_scope, session_display_process, stop_scope, scope_name
from scope_launch import permitted_command
from sidebar_performance import Menu


def session():
    return {"schema_version": 1, "state": "command_running", "source_system": "ports",
            "game_identity": "ports:/roms/ports/Untested game.sh", "boot_id": "boot-id",
            "session_id": "89ebb6a2-0547-44a5-b94a-9aa12851fc30"}


class CustomScopeTests(unittest.TestCase):
    def test_identity_is_session_not_title_and_only_ports(self):
        data = session()
        unit = scope_name(data)
        self.assertEqual(unit, "rg52-custom-game-89ebb6a2-0547-44a5-b94a-9aa12851fc30.scope")
        self.assertEqual(scope_name({**data, "game_identity": "ports:/roms/ports/Another title.sh"}), unit)
        self.assertIsNone(scope_name({**data, "state": "frontend"}))
        self.assertIsNone(scope_name({**data, "source_system": "ppsspp"}))
        self.assertIsNone(scope_name({**data, "session_id": "../emulationstation.service"}))

    def test_stop_only_exact_verified_current_game_scope(self):
        data = session()
        unit = scope_name(data)
        with patch("scope_control.member", return_value=True) as member, \
             patch("scope_control.subprocess.run", return_value=Mock(returncode=0)) as run:
            self.assertEqual(active_scope(data, 123), unit)
            self.assertFalse(stop_scope(data, 123, unit, lambda: False))
            self.assertFalse(stop_scope(data, 123, "emulationstation.service", lambda: True))
            member.return_value = False
            self.assertFalse(stop_scope(data, 123, unit, lambda: True))
            run.assert_not_called()
            member.return_value = True
            self.assertTrue(stop_scope(data, 123, unit, lambda: True))
            run.assert_called_once_with(["/usr/bin/systemctl", "stop", "--", unit],
                                        check=False, timeout=7)

    def test_detached_display_owner_requires_exact_scope_and_live_frontend(self):
        data = {**session(), "frontend_pid": 10, "frontend_start_ticks": 100}
        parentage = Mock(side_effect=lambda pid, parent, ticks: (pid, parent, ticks) == (10, 10, 100))
        with patch("scope_control.member", return_value=True) as member:
            self.assertTrue(session_display_process(data, 123, parentage))
            member.assert_called_once_with(123, scope_name(data))
            self.assertFalse(session_display_process(data, 10, parentage))
            self.assertFalse(session_display_process({**data, "source_system": "gba"}, 123, parentage))
            self.assertFalse(session_display_process({**data, "state": "frontend"}, 123, parentage))
            self.assertFalse(session_display_process({**data, "frontend_start_ticks": 101}, 123, parentage))
            member.return_value = False
            self.assertFalse(session_display_process(data, 123, parentage))
            self.assertTrue(session_display_process(data, 123, lambda *_: True))

    def test_stock_command_preserves_new_title_or_nested_existing_native_exit(self):
        rom = "/roms/ports/Brand new title.sh"
        self.assertEqual(permitted_command([rom]), rom)
        self.assertEqual(permitted_command(["/usr/bin/python3", "-I", "-B",
              "/usr/lib/rg52-quick-menu/launch_quit.py", "port", rom]), rom)
        self.assertIsNone(permitted_command(["sudo", rom]))

    def test_force_only_menu_and_existing_native_with_separate_force_option(self):
        menu = Menu.open(None, None, None, True, force=True)
        self.assertEqual(menu.rows()[-1], "EXIT GAME")
        menu.handle("up")
        self.assertIsNone(menu.handle("accept"))
        self.assertEqual(menu.handle("accept"), "close")
        menu.handle("down")
        self.assertEqual(menu.handle("accept"), "exit")
        both = Menu.open(None, None, None, True, extra_force=True)
        self.assertEqual(both.rows()[-2:], ["EXIT GAME", "FORCE EXIT"])
        both.handle("up")
        self.assertIsNone(both.handle("accept"))
        self.assertEqual(both.hint(), "UNSAVED PROGRESS LOST")
        both.handle("down")
        self.assertEqual(both.handle("accept"), "force_exit")
