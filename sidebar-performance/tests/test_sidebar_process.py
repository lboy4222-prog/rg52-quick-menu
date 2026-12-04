from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]


class SidebarProcessTests(unittest.TestCase):
    def test_process_has_distinct_kernel_name(self):
        cli = ("from pathlib import Path; from sidebar_process import name_sidebar_process; "
               "name_sidebar_process(); print(Path('/proc/self/comm').read_text().strip())")
        result = subprocess.run([sys.executable, "-c", cli], cwd=HERE, check=True,
                                text=True, capture_output=True)
        self.assertEqual(result.stdout.strip(), "rg52-sidebar")
