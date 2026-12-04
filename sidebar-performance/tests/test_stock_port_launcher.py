import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launch_quit import EXPECTED, active_session, main


class StockPortLaunchTests(unittest.TestCase):
    def test_stock_port_exec_without_an_extra_argument(self):
        launcher = EXPECTED["port"][2]
        with patch("launch_quit.run", return_value=0) as run:
            self.assertEqual(main(["port", launcher]), 0)
            run.assert_called_once_with("port", [launcher])
        for args in ([], ["port"], ["ra", "/usr/local/bin/retroarch"], ["unknown", launcher]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                main(args)

    def test_stock_port_accepts_shared_cpu_profile_only_for_current_session(self):
        launcher = EXPECTED["port"][2]
        sid = "89ebb6a2-0547-44a5-b94a-9aa12851fc30"
        record = {"schema_version": 1, "state": "command_running", "source_system": "ports",
                  "game_identity": "ports:" + launcher, "session_id": sid}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "session.json"
            for profile in (None, "launch"):
                path.write_text(json.dumps({**record, "performance_profile": profile}))
                self.assertEqual(active_session(path, "port", launcher), sid)
                self.assertIsNone(active_session(path, "port", "/roms/ports/Different game.sh"))
            for invalid in ({"state": "frontend"}, {"source_system": "ppsspp"},
                            {"performance_profile": "retroarch64"}, {"session_id": "../other"}):
                path.write_text(json.dumps({**record, "performance_profile": "launch", **invalid}))
                self.assertIsNone(active_session(path, "port", launcher))
