"""Pruebas del simulador.

``SmokeTests`` lanzan el script real en un subproceso para detectar fallos de
importación, de codificación y del bucle de entrada. ``ShellTests`` cargan el
módulo en memoria y comprueban el comportamiento del sistema de archivos
virtual y de los comandos que lo modifican.
"""

import importlib.util
import subprocess
import sys
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "Kali-Linux-Virtual-Terminal"


def load_simulator():
    loader = SourceFileLoader("kali_simulator_under_test", str(SCRIPT))
    spec = importlib.util.spec_from_loader("kali_simulator_under_test", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


SIMULATOR = load_simulator()


class ShellTests(unittest.TestCase):
    def setUp(self):
        self.shell = SIMULATOR.KaliLinuxShell()
        self.run_command = self.shell.interpreter.execute_command

    def test_mkdir_cd_pwd(self):
        self.assertEqual(self.run_command("mkdir /root/proyecto"), "")
        self.assertEqual(self.run_command("cd /root/proyecto"), "")
        self.assertEqual(self.run_command("pwd"), "/root/proyecto")

    def test_cd_rejects_unknown_directory(self):
        message = self.run_command("cd /no-existe")
        self.assertIn("No such file or directory", message)
        self.assertEqual(self.run_command("pwd"), "/root")

    def test_cd_supports_parent_and_home(self):
        self.run_command("mkdir -p /root/a/b")
        self.run_command("cd /root/a/b")
        self.run_command("cd ..")
        self.assertEqual(self.run_command("pwd"), "/root/a")
        self.run_command("cd ~")
        self.assertEqual(self.run_command("pwd"), "/root")

    def test_echo_redirect_and_cat(self):
        self.run_command('echo "hola mundo" > /root/nota.txt')
        self.assertEqual(self.run_command("cat /root/nota.txt"), "hola mundo")
        self.run_command('echo "segunda" >> /root/nota.txt')
        self.assertEqual(self.run_command("cat /root/nota.txt"), "hola mundo\nsegunda")

    def test_echo_to_missing_directory_fails(self):
        message = self.run_command("echo hola > /no-existe/nota.txt")
        self.assertIn("No such file or directory", message)

    def test_cat_does_not_match_paths_by_substring(self):
        # Regression: cat used to return /etc/passwd for any name containing "passwd".
        self.assertIn("No such file", self.run_command("cat micontrasena.txt"))

    def test_rm_requires_recursive_flag_for_directories(self):
        self.run_command("mkdir /root/dir")
        self.assertIn("Is a directory", self.run_command("rm /root/dir"))
        self.assertEqual(self.run_command("rm -r /root/dir"), "")
        self.assertIn("No such file", self.run_command("cat /root/dir"))

    def test_cp_and_mv(self):
        self.run_command("touch /root/a.txt")
        self.run_command("echo datos > /root/a.txt")
        self.assertEqual(self.run_command("cp /root/a.txt /root/b.txt"), "")
        self.assertEqual(self.run_command("cat /root/b.txt"), "datos")
        self.assertEqual(self.run_command("mv /root/b.txt /root/c.txt"), "")
        self.assertIn("No such file", self.run_command("cat /root/b.txt"))
        self.assertEqual(self.run_command("cat /root/c.txt"), "datos")

    def test_mv_to_itself_keeps_the_file(self):
        # Regression: parent[name] = node followed by del source_parent[name]
        # hit the same slot, so mv a.txt a.txt deleted the file.
        self.run_command("echo datos > /root/a.txt")
        message = self.run_command("mv /root/a.txt /root/a.txt")
        self.assertIn("same file", message)
        self.assertEqual(self.run_command("cat /root/a.txt"), "datos")

    def test_mv_into_its_own_directory_keeps_the_file(self):
        self.run_command("echo datos > /root/a.txt")
        self.assertIn("same file", self.run_command("mv /root/a.txt /root"))
        self.assertEqual(self.run_command("cat /root/a.txt"), "datos")

    def test_mv_directory_into_itself_is_rejected(self):
        self.run_command("mkdir -p /root/dir/sub")
        self.run_command("echo dentro > /root/dir/sub/nota.txt")
        message = self.run_command("mv /root/dir /root/dir/sub")
        self.assertIn("subdirectorio", message)
        self.assertEqual(self.run_command("cat /root/dir/sub/nota.txt"), "dentro")

    def test_chmod_changes_permissions(self):
        self.run_command("touch /root/a.txt")
        self.run_command("chmod 600 /root/a.txt")
        listing = self.run_command("ls -l /root")
        line = next(line for line in listing.splitlines() if line.startswith("a.txt"))
        self.assertIn("600", line)

    def test_ls_lists_real_children(self):
        self.run_command("mkdir /root/alpha")
        listing = self.run_command("ls /root")
        self.assertIn("alpha/", listing)
        self.assertNotIn("etc", listing)

    def test_grep_searches_real_content(self):
        self.run_command("touch /root/log.txt")
        self.run_command("echo error-de-prueba > /root/log.txt")
        self.run_command("touch /root/otro.txt")
        self.run_command("echo otra-cosa > /root/otro.txt")
        result = self.run_command("grep error /root")
        self.assertIn("log.txt", result)
        self.assertNotIn("otra-cosa", result)

    def test_find_by_name(self):
        self.run_command("mkdir -p /root/sub")
        self.run_command("touch /root/sub/objetivo.txt")
        self.run_command("touch /root/otro.txt")
        result = self.run_command("find /root -name objetivo.txt")
        self.assertEqual(result, "/root/sub/objetivo.txt")

    def test_ping_uses_one_resolved_address(self):
        output = self.run_command("ping ejemplo.com")
        header = output.splitlines()[1]
        address = header.split("(")[1].split(")")[0]
        replies = [line for line in output.splitlines() if line.startswith("64 bytes")]
        self.assertEqual(len(replies), 4)
        for reply in replies:
            self.assertIn(address, reply)

    def test_ps_aux_and_sudo_list_are_reachable(self):
        self.assertIn("USER", self.run_command("ps aux"))
        self.assertIn("Sudoers", self.run_command("sudo -l"))
        self.assertEqual(self.run_command("sudo whoami"), "root")

    def test_su_switches_user_and_home(self):
        self.run_command("su kali")
        self.assertEqual(self.run_command("whoami"), "kali")
        self.assertEqual(self.run_command("pwd"), "/home/kali")

    def test_history_numbers_from_one(self):
        self.run_command("whoami")
        self.run_command("pwd")
        lines = [line for line in self.run_command("history").splitlines() if line.strip()]
        self.assertTrue(lines[0].strip().startswith("1"))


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

    def test_file_session_end_to_end(self):
        result = self.run_script(
            "mkdir /root/demo",
            "cd /root/demo",
            'echo "hola mundo" > saludo.txt',
            "cat saludo.txt",
            "ls",
            "exit",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hola mundo", result.stdout)
        self.assertIn("saludo.txt", result.stdout)


if __name__ == "__main__":
    unittest.main()
