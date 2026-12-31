"""Integração opt-in quando o compilador está no PATH do Linux."""

from pathlib import Path
import shutil
import subprocess
import sys
import unittest


class BloodTest(unittest.TestCase):
    @unittest.skipUnless(
        sys.platform == "linux" and shutil.which("blood"),
        "Blood requer Ubuntu com compilador local",
    )
    def test_modelo_e_contraprova(self):
        script = Path(__file__).parent / "blood" / "run.sh"
        subprocess.run(["bash", str(script)], timeout=300, check=True)


if __name__ == "__main__":
    unittest.main()
