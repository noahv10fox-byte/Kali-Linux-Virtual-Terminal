"""Pruebas de humo del simulador.

Lanzan el script real en un subproceso y comprueban que arranca, responde a
``help`` y termina con ``exit``. Así se detectan fallos de importación, de
codificación y de bucle de entrada sin depender de una terminal interactiva.
"""

import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "Kali-Linux-Virtual-Terminal"


class SmokeTests(unittest.TestCase):
    def run_script(self, *commands: str, timeout: int = 30) -> subprocess.CompletedProcess:
        payload = "\n".join(commands) + "\n"
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(SCRIPT.parent),
        )

    def test_starts_and_exits(self):
        result = self.run_script("exit")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("KALI", result.stdout.upper())

    def test_help_lists_commands(self):
        result = self.run_script("help", "exit")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("whoami", result.stdout.lower())

    def test_tools_lists_security_tools(self):
        result = self.run_script("tools", "exit")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())

    def test_unknown_command_does_not_crash(self):
        result = self.run_script("comando-que-no-existe", "exit")
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
