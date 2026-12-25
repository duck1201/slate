"""A janela de verdade, num GNOME isolado: precisa de gnome-shell e dbus-run-session instalados."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class WindowTest(unittest.TestCase):
    def test_mouse_wheel_scrolls_everywhere(self):
        self.drive("a roda do mouse não rolou")

    def test_window_is_born_and_dies_in_order(self):
        self.drive("não aconteceu", "vida")

    def drive(self, complaint, *kind):
        with tempfile.TemporaryDirectory(prefix="slate-") as name:
            folder = Path(name)
            env = {**os.environ, "GSETTINGS_BACKEND": "memory", "WAYLAND_DISPLAY": "", "DISPLAY": ""}
            for key, inner in (
                ("XDG_RUNTIME_DIR", "run"),
                ("XDG_CONFIG_HOME", "cfg"),
                ("XDG_DATA_HOME", "dados"),
                ("XDG_CACHE_HOME", "cache"),
            ):
                (folder / inner).mkdir(mode=0o700)
                env[key] = str(folder / inner)
            env.pop("SLATE_DIR", None)
            env.pop("WEBKIT_DISABLE_COMPOSITING_MODE", None)
            done = subprocess.run(
                [
                    "dbus-run-session",
                    "--",
                    sys.executable,
                    str(Path(__file__).with_name("janela_real.py")),
                    name,
                    *kind,
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=180,
            )
            lines = [line for line in done.stdout.splitlines() if line.startswith("RESULTADO ")]
            self.assertTrue(lines, done.stderr[-3000:])
        for place, (before, after) in json.loads(lines[0].removeprefix("RESULTADO ")).items():
            with self.subTest(place):
                self.assertGreater(after, before + 50, f"{complaint}: {place}")


if __name__ == "__main__":
    unittest.main()
