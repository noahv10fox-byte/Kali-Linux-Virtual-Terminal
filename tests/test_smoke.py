"""Pruebas del simulador.

``SmokeTests`` lanzan el script real en un subproceso para detectar fallos de
importación, de codificación y del bucle de entrada. ``ShellTests`` cargan el
módulo en memoria y comprueban el comportamiento del sistema de archivos
virtual y de los comandos que lo modifican.
"""

import hashlib
import importlib.util
from datetime import datetime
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

    def test_dig_and_nslookup_report_the_same_host_address(self):
        dig = self.run_command("dig ejemplo.com")
        answer = next(line for line in dig.splitlines() if "\tIN\tA\t" in line)
        address = answer.rsplit("\t", 1)[1]
        self.assertIn(";; SERVER: 8.8.8.8#53(8.8.8.8)", dig)
        self.assertIn(f"Address: {address}", self.run_command("nslookup ejemplo.com"))
        header = self.run_command("ping ejemplo.com").splitlines()[1]
        self.assertIn(f"({address})", header)

    def test_whois_dates_are_current_and_relative(self):
        output = self.run_command("whois ejemplo.com")
        lines = output.splitlines()
        updated = next(line for line in lines if line.startswith("Updated Date:"))
        expiry = next(line for line in lines if line.startswith("Registry Expiry Date:"))
        self.assertEqual(int(updated.split(": ", 1)[1][:4]), datetime.now().year)
        self.assertEqual(int(expiry.split(": ", 1)[1][:4]), datetime.now().year + 1)
        self.assertIn("Creation Date: 2010-01-15", output)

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


class SecurityToolTests(unittest.TestCase):
    def setUp(self):
        self.shell = SIMULATOR.KaliLinuxShell()
        self.run_command = self.shell.interpreter.execute_command

    def test_nmap_localhost_reports_the_model_ports(self):
        # Regression: nmap printed a random subset of unrelated ports and
        # claimed "993 filtered" on top of them.
        output = self.run_command("nmap 127.0.0.1")
        self.assertIn("Nmap scan report for localhost (127.0.0.1)", output)
        for port in ("22", "80", "443", "3306", "5432", "8080", "8888"):
            self.assertRegex(output, rf"(?m)^{port}/tcp\s+open\s+")
        self.assertNotIn("445/tcp", output)
        self.assertIn("Not shown: 993 closed tcp ports", output)

    def test_nmap_does_not_confuse_options_with_the_target(self):
        self.assertIn("no se especificó un objetivo", self.run_command("nmap -sV"))
        output = self.run_command("nmap -p 22 192.168.1.100")
        self.assertIn("kali-linux (192.168.1.100)", output)
        self.assertIn("22/tcp", output)
        self.assertNotIn("80/tcp", output)

    def test_nmap_sV_uses_the_model_versions(self):
        output = self.run_command("nmap -sV 127.0.0.1")
        self.assertIn("VERSION", output)
        self.assertIn("OpenSSH 9.4p1", output)

    def test_hydra_reads_the_virtual_wordlist(self):
        self.run_command("echo mala > /root/passwords.txt")
        self.run_command("echo toor >> /root/passwords.txt")
        output = self.run_command("hydra -l root -P /root/passwords.txt ssh 127.0.0.1")
        self.assertIn("[22][ssh] host: 127.0.0.1", output)
        self.assertIn("login: root", output)
        self.assertIn("password: toor", output)
        self.assertIn("1 valid password found", output)

    def test_hydra_respects_the_model_service_and_credentials(self):
        # Regression: hydra warned about a refused connection and then
        # printed a valid root:toor login on the same port.
        refused = self.run_command("hydra -l root -p toor ftp 127.0.0.1")
        self.assertIn("Connection refused", refused)
        self.assertNotIn("login:", refused)
        wrong = self.run_command("hydra -l root -p mala ssh 127.0.0.1")
        self.assertNotIn("login:", wrong)
        self.assertIn("0 valid passwords found", wrong)

    def test_hydra_rejects_a_missing_wordlist(self):
        message = self.run_command("hydra -l root -P /no-existe.txt ssh 127.0.0.1")
        self.assertIn("no se encontró", message)

    def test_wordlists_exist_and_hydra_can_use_them(self):
        listing = self.run_command("wordlist")
        self.assertIn("/usr/share/wordlists", listing)
        for name in ("rockyou.txt", "common.txt", "passwords.txt", "users.txt"):
            self.assertIsNotNone(
                self.shell.vm.filesystem.get_node(f"/usr/share/wordlists/{name}"),
                name,
            )
        with_rockyou = self.run_command("hydra -l root -P /usr/share/wordlists/rockyou.txt ssh 127.0.0.1")
        self.assertIn("login: root", with_rockyou)
        self.assertIn("password: toor", with_rockyou)
        with_users = self.run_command("hydra -L /usr/share/wordlists/users.txt -p toor ssh 127.0.0.1")
        self.assertIn("login: root", with_users)
        self.assertIn("1 valid password found", with_users)

    def test_wordlist_reports_real_sizes(self):
        first = self.run_command("wordlist")
        self.assertEqual(first, self.run_command("wordlist"))
        node = self.shell.vm.filesystem.get_node("/usr/share/wordlists/common.txt")
        words = len([line for line in node["content"].splitlines() if line.strip()])
        self.assertIn(f"({words} palabras)", first)
        listing = self.run_command("ls /usr/share/wordlists")
        for name in ("rockyou.txt", "common.txt", "passwords.txt", "users.txt"):
            self.assertIn(name, listing)

    def test_nmap_remote_profile_is_stable(self):
        # Regression: every scan built a new random port list for the same host.
        def profile(output):
            header = next(line for line in output.splitlines() if line.startswith("Nmap scan report"))
            ports = [line for line in output.splitlines() if "/tcp" in line]
            return header, ports

        first = profile(self.run_command("nmap 203.0.113.45"))
        second = profile(self.run_command("nmap 203.0.113.45"))
        self.assertEqual(first, second)
        self.assertTrue(first[1])

    def test_gobuster_reads_the_default_wordlist(self):
        output = self.run_command("gobuster dir -u http://10.0.0.5")
        self.assertIn("Wordlist:                /usr/share/wordlists/common.txt", output)
        self.assertIn("/admin", output)
        self.assertIn("/backup", output)
        self.assertIn("(Status: 403)", output)
        self.assertIn("Probadas 31 rutas", output)

    def test_gobuster_only_reports_the_given_wordlist(self):
        self.run_command("echo admin > /root/dirs.txt")
        self.run_command("echo login >> /root/dirs.txt")
        output = self.run_command("gobuster dir -u http://10.0.0.5 -w /root/dirs.txt")
        self.assertIn("Wordlist:                /root/dirs.txt", output)
        self.assertIn("/admin", output)
        self.assertIn("/login", output)
        self.assertNotIn("/backup", output)
        missing = self.run_command("gobuster dir -u http://10.0.0.5 -w /no-existe.txt")
        self.assertIn("no se encontró el archivo de wordlist", missing)

    def test_wpscan_reads_users_and_passwords_from_the_wordlists(self):
        output = self.run_command("wpscan --url http://wp.local")
        self.assertIn("Enumerating users from /usr/share/wordlists/users.txt", output)
        self.assertIn("Password attack using /usr/share/wordlists/passwords.txt", output)
        self.assertIn("Users found: root, kali, admin", output)
        self.assertIn("Tried 250 combinations", output)
        self.assertIn("Valid combination found: root / toor", output)

    def test_wpscan_uses_the_given_files_and_reports_missing_ones(self):
        self.run_command("echo kali > /root/usuarios.txt")
        self.run_command("echo mala > /root/claves.txt")
        self.run_command("echo kali >> /root/claves.txt")
        output = self.run_command(
            "wpscan --url http://wp.local -U /root/usuarios.txt -P /root/claves.txt"
        )
        self.assertIn("Users found: kali", output)
        self.assertIn("Tried 2 combinations", output)
        self.assertIn("Valid combination found: kali / kali", output)
        missing = self.run_command("wpscan --url http://wp.local -P /no-existe.txt")
        self.assertIn("no se encontró el archivo de contraseñas", missing)

    def test_scan_uses_the_model_ports_and_exploits(self):
        output = self.run_command("scan full")
        for port in ("22", "80", "443", "3306", "5432", "8080", "8888"):
            self.assertIn(f"{port}/tcp", output)
        self.assertNotIn("21/tcp", output)
        self.assertIn("SSH: OpenSSH 9.4p1", output)
        self.assertIn("CVE-2014-6271", output)  # shellshock, puerto 80 abierto
        self.assertIn("CVE-2021-44228", output)  # log4shell, puerto 8080 abierto
        self.assertNotIn("CVE-2011-2523", output)  # vsftpd, puerto 21 cerrado
        self.assertNotIn("CVE-2019-12345", output)
        self.assertIn("3 vulnerabilidades encontradas", output)

    def test_scan_modes_only_run_their_section(self):
        ports_only = self.run_command("scan ports")
        self.assertIn("22/tcp", ports_only)
        self.assertNotIn("Detectando servicios", ports_only)
        services = self.run_command("scan services")
        self.assertIn("MySQL: MySQL 8.0.34", services)
        self.assertNotIn("Escaneando vulnerabilidades", services)
        vuln = self.run_command("scan vuln")
        self.assertIn("shellshock", vuln)
        self.assertNotIn("22/tcp", vuln)

    def test_vulnerability_scan_matches_the_nmap_profile(self):
        nmap_output = self.run_command("nmap 203.0.113.45")
        ports = [line.split("/")[0].strip() for line in nmap_output.splitlines() if "/tcp" in line]
        report = self.run_command("vulnerability-scan 203.0.113.45")
        self.assertIn("Puertos abiertos analizados: " + ", ".join(ports), report)
        expected = [
            info for info in SIMULATOR.EXPLOITS.values() if str(info["port"]) in ports
        ]
        self.assertIn(f"Vulnerabilidades encontradas: {len(expected)}", report)
        for info in expected:
            self.assertIn(info["cve"], report)

    def test_vulnerability_scan_local_uses_only_open_ports(self):
        report = self.run_command("vulnerability-scan 127.0.0.1")
        self.assertIn("Vulnerabilidades encontradas: 3", report)
        self.assertIn("CVE-2014-6271", report)
        self.assertNotIn("CVE-2011-2523", report)
        self.assertNotIn("Remote Code Execution", report)

    def test_vulnerability_scan_writes_the_report_file(self):
        output = self.run_command("vulnerability-scan 127.0.0.1")
        self.assertIn("Reporte guardado en: /root/reports/scan_report.html", output)
        fs = self.shell.vm.filesystem
        self.assertTrue(fs.is_directory(fs.get_node("/root/reports")))
        node = fs.get_node("/root/reports/scan_report.html")
        self.assertIsNotNone(node)
        self.assertEqual(node["type"], "file")
        self.assertGreater(node["size"], 0)
        content = node["content"]
        self.assertIn("<!DOCTYPE html>", content)
        self.assertIn("127.0.0.1", content)
        self.assertIn("Hallazgos: 3", content)
        self.assertIn("CVE-2014-6271", content)
        self.assertIn("CVE-2021-44228", content)
        self.assertNotIn("CVE-2011-2523", content)
        self.assertIn("scan_report.html", self.run_command("ls /root/reports"))
        # Volver a escanear sobrescribe el informe en lugar de acumularlo.
        self.run_command("vulnerability-scan 127.0.0.1")
        again = fs.get_node("/root/reports/scan_report.html")["content"]
        self.assertEqual(again.count("<!DOCTYPE html>"), 1)

    def test_crack_reads_the_model_shadow_and_rockyou(self):
        output = self.run_command("crack /etc/shadow")
        self.assertIn("Usando diccionario: /usr/share/wordlists/rockyou.txt", output)
        self.assertIn("Tipo de hash: sha512", output)
        self.assertIn("root: toor", output)
        self.assertIn("kali: kali", output)
        self.assertIn("2 de 2 hashes cracked", output)

    def test_crack_matches_real_hashes_against_the_wordlist(self):
        md5_password = hashlib.md5(b"password").hexdigest()
        sha256_kali = hashlib.sha256(b"kali").hexdigest()
        md5_absent = hashlib.md5(b"noestapass").hexdigest()
        self.run_command(f"echo alice:{md5_password} > /root/hashes.txt")
        self.run_command(f"echo bob:{sha256_kali} >> /root/hashes.txt")
        self.run_command(f"echo carol:{md5_absent} >> /root/hashes.txt")
        output = self.run_command("crack /root/hashes.txt")
        self.assertIn("alice: password", output)
        self.assertIn("bob: kali", output)
        self.assertIn("carol: hash no encontrado", output)
        self.assertIn("2 de 3 hashes cracked", output)

    def test_crack_uses_the_given_wordlist_and_rejects_missing_files(self):
        digest = hashlib.md5(b"secreta").hexdigest()
        self.run_command(f"echo dave:{digest} > /root/otro.txt")
        self.run_command("echo secreta > /root/lista.txt")
        found = self.run_command("crack /root/otro.txt -w /root/lista.txt")
        self.assertIn("dave: secreta", found)
        self.assertIn("1 de 1 hashes cracked", found)
        missing_words = self.run_command("crack /root/otro.txt -w /no-existe.txt")
        self.assertIn("no se encontró el archivo de wordlist", missing_words)
        missing_hashes = self.run_command("crack /no-existe.txt")
        self.assertIn("no se encontró el archivo de hashes", missing_hashes)

    def test_enum_uses_the_model_users_groups_and_processes(self):
        output = self.run_command("enum 10.10.10.5")
        self.assertIn("Enumerando: 10.10.10.5", output)
        self.assertIn("Hostname: kali-linux", output)
        self.assertIn("6.6.9-amd64", output)
        self.assertNotIn("Kernel 5.x.x", output)
        self.assertIn("root (uid=0)", output)
        self.assertIn("kali (uid=1000)", output)
        self.assertNotIn("guest", output)
        self.assertIn("root (gid=0)", output)
        self.assertIn("kali (gid=1000)", output)
        self.assertNotIn("wheel", output)
        for name, process in self.shell.vm.processes.items():
            self.assertIn(f"[{process['pid']}] {name}", output)
        self.assertNotIn("[600] apache2", output)

    def test_john_cracks_real_hashes_and_the_model_shadow(self):
        sha256_password = hashlib.sha256(b"password").hexdigest()
        md5_absent = hashlib.md5(b"noestapass").hexdigest()
        self.run_command(f"echo alice:{sha256_password} > /root/john.txt")
        self.run_command(f"echo bob:{md5_absent} >> /root/john.txt")
        output = self.run_command("john /root/john.txt")
        self.assertIn("password         (alice)", output)
        self.assertIn("bob: hash no encontrado", output)
        self.assertIn("1 password hashes cracked (1 of 2)", output)
        shadow = self.run_command("john /etc/shadow")
        self.assertIn("toor             (root)", shadow)
        self.assertIn("kali             (kali)", shadow)
        self.assertIn("2 password hashes cracked (2 of 2)", shadow)

    def test_hashcat_uses_real_hashes_and_the_given_wordlist(self):
        digest = hashlib.md5(b"secreta").hexdigest()
        self.run_command(f"echo secreta > /root/lista.txt")
        self.run_command(f"echo dave:{digest} > /root/hashcat.txt")
        output = self.run_command("hashcat -m 0 /root/hashcat.txt /root/lista.txt")
        self.assertIn(f"{digest}:secreta", output)
        self.assertIn("Recovered........: 1/1 (100.0%) Digests", output)
        self.assertIn("Status...........: Cracked", output)
        missed = self.run_command("hashcat -m 0 /root/hashcat.txt")
        self.assertIn("Recovered........: 0/1 (0.0%) Digests", missed)
        self.assertNotIn("secreta", missed)

    def test_john_and_hashcat_reject_missing_files(self):
        self.assertIn("no se encontró el archivo de hashes", self.run_command("john /no-existe.txt"))
        self.assertIn("no se encontró el archivo de hashes", self.run_command("hashcat -m 0 /no-existe.txt"))
        self.assertIn(
            "no se encontró el archivo de wordlist",
            self.run_command("hashcat -m 0 /etc/shadow /no-existe.txt"),
        )
        self.assertIn("modo no soportado", self.run_command("hashcat -m 9999 /etc/shadow"))

    def test_sqlmap_uses_the_model_and_the_parameter_wordlist(self):
        self.run_command("echo id > /root/params.txt")
        self.run_command("echo page >> /root/params.txt")
        output = self.run_command(
            "sqlmap -u http://localhost/item.php --params /root/params.txt"
        )
        self.assertIn("Servicio HTTP detectado en localhost (127.0.0.1:80)", output)
        self.assertIn("Parámetro vulnerable encontrado: 'id'", output)
        self.assertNotIn("'page'", output)
        self.assertIn("SGBD: MySQL", output)
        self.assertIn("Base de datos actual: webapp_db", output)
        users = self.run_command("sqlmap -u http://localhost/login.php --users")
        self.assertIn("root (uid=0)", users)
        self.assertIn("kali (uid=1000)", users)
        self.assertNotIn("admin (uid=1)", users)
        passwords = self.run_command("sqlmap -u http://localhost/login.php --passwords")
        self.assertIn("root: toor", passwords)
        self.assertIn("kali: kali", passwords)
        self.assertNotIn("mysql: password", passwords)
        dbs = self.run_command("sqlmap -u http://localhost/login.php --dbs")
        self.assertIn("Base de datos        : 'webapp_db'", dbs)
        self.assertIn("Base de datos        : 'information_schema'", dbs)
        self.assertNotIn("'admin_db'", dbs)

    def test_sqlmap_requires_a_parameter_source(self):
        empty = self.run_command("sqlmap -u http://localhost/item.php")
        self.assertIn("No se encontraron parámetros que probar", empty)
        self.run_command("echo id > /root/params.txt")
        query = self.run_command("sqlmap -u 'http://localhost/item.php?name=1'")
        self.assertIn("Parámetro vulnerable encontrado: 'name'", query)
        missing = self.run_command("sqlmap -u http://localhost/item.php --params /no-existe.txt")
        self.assertIn("no se encontró el archivo de parámetros", missing)

    def test_help_lists_the_current_tool_syntax(self):
        output = self.run_command("help")
        self.assertIn("nikto               - Scanner web: -h [host|URL] [-p puerto] [-w wordlist]", output)
        self.assertIn("sqlmap              - Inyección SQL: -u [URL]", output)
        self.assertIn("aircrack-ng         - Crack de WiFi: [-b BSSID] [-w wordlist]", output)
        self.assertIn("airodump-ng         - Monitor WiFi: [interfaz] [-c canal]", output)

    def test_nikto_uses_the_host_profile_and_the_route_wordlist(self):
        self.run_command("echo admin > /root/rutas.txt")
        self.run_command("echo config >> /root/rutas.txt")
        self.run_command("echo inexistente >> /root/rutas.txt")
        output = self.run_command("nikto -h localhost -w /root/rutas.txt")
        self.assertIn("Target IP: 127.0.0.1", output)
        self.assertIn("Target Port: 80", output)
        self.assertIn("Server: Apache httpd 2.4.57", output)
        self.assertIn("+ /admin: HTTP 200 (accesible)", output)
        self.assertIn("+ /config: HTTP 403 (acceso denegado)", output)
        self.assertNotIn("/inexistente", output)
        self.assertIn("+ 3 rutas probadas, 2 hallazgos", output)
        self.assertIn("+ 1 host(s) tested", output)
        default = self.run_command("nikto -h localhost")
        self.assertIn("+ /admin: HTTP 200", default)
        self.assertNotIn("No CGI Directories found", default)
        self.assertNotIn("The X-Frame-Options header is missing", default)
        closed = self.run_command("nikto -h localhost -p 22")
        self.assertIn("no ofrece HTTP", closed)
        missing = self.run_command("nikto -h localhost -w /no-existe.txt")
        self.assertIn("no se encontró el archivo de rutas", missing)

    def test_searchsploit_uses_the_exploit_catalogue(self):
        output = self.run_command("searchsploit smb")
        self.assertIn("CVE-2017-0144", output)
        self.assertIn("/usr/share/exploitdb/exploits/smb/ms17_010_eternalblue", output)
        self.assertIn("1 resultado(s) para: smb", output)
        self.assertNotIn("CVE-2011-2523", output)
        http = self.run_command("searchsploit http")
        self.assertIn("3 resultado(s) para: http", http)
        self.assertIn("CVE-2014-6271", http)
        self.assertIn("CVE-2021-44228", http)
        titled = self.run_command("searchsploit -t backdoor")
        self.assertIn("CVE-2011-2523", titled)
        self.assertNotIn("CVE-2014-6271", titled)
        self.assertIn("ms17_010_eternalblue", self.run_command("searchsploit 445"))
        self.assertIn("0 resultado(s) para: zzz", self.run_command("searchsploit zzz"))

    def test_cve_search_reports_catalogue_entries(self):
        output = self.run_command("cve-search CVE-2021-44228")
        self.assertIn("CVE Search Results (1)", output)
        self.assertIn("Exploit: log4shell", output)
        self.assertIn("Servicio: http (8080)", output)
        self.assertIn("Severidad: CRITICAL", output)
        self.assertIn("CVSS: 9.8", output)
        product = self.run_command("cve-search -p http")
        self.assertIn("CVE Search Results (3)", product)
        self.assertNotIn("CVE-2011-2523", product)
        self.assertIn(
            "No hay CVEs en el catálogo",
            self.run_command("cve-search CVE-1999-0001"),
        )

    def test_lynis_audits_the_model(self):
        first = self.run_command("lynis")
        self.assertEqual(first, self.run_command("lynis"))
        self.assertIn("Lynis 3.0.9", first)
        self.assertIn("SSH remote root login enabled", first)
        self.assertIn("SSH password authentication enabled", first)
        self.assertIn("base de datos accesible desde la red: 3306, 5432", first)
        self.assertIn("servicio HTTP alternativo expuesto: 8080, 8888", first)
        self.assertIn("[!] 4 issues encontrados", first)
        self.assertIn("Hardening index: 40/100", first)
        self.assertNotIn("Score:", first)

    def test_airodump_ng_lists_the_wifi_model(self):
        output = self.run_command("airodump-ng")
        self.assertIn("Casa-Gomez", output)
        self.assertIn("AA:BB:CC:DD:EE:FF", output)
        self.assertIn("AA:BB:CC:DD:EE:01", output)
        self.assertIn("Oficina-Piso2", output)
        self.assertIn("Cafeteria-Libre", output)
        self.assertIn("3 redes, 3 estaciones", output)
        channel = self.run_command("airodump-ng wlan0 -c 6")
        self.assertIn("Oficina-Piso2", channel)
        self.assertNotIn("Casa-Gomez", channel)
        self.assertIn("1 redes, 1 estaciones", channel)
        self.assertIn("interfaz no encontrada", self.run_command("airodump-ng wlan9"))
        self.assertIn("canal inválido", self.run_command("airodump-ng wlan0 -c once"))

    def test_aircrack_ng_cracks_the_modelled_network(self):
        self.run_command("echo incorrecta > /root/wifi.txt")
        self.run_command("echo letmein >> /root/wifi.txt")
        output = self.run_command("aircrack-ng -b AA:BB:CC:DD:EE:FF -w /root/wifi.txt captura.cap")
        self.assertIn("SSID: Casa-Gomez", output)
        self.assertIn("BSSID: AA:BB:CC:DD:EE:FF", output)
        self.assertIn("KEY FOUND! [ letmein ]", output)
        self.assertIn("2/2 keys tested", output)
        self.assertIn("Master Key", output)
        office = self.run_command("aircrack-ng -b 11:22:33:44:55:66 -w /root/wifi.txt")
        self.assertIn("Passphrase not in dictionary", office)
        self.assertNotIn("KEY FOUND", office)
        self.assertIn(
            "BSSID no encontrada",
            self.run_command("aircrack-ng -b ZZ:BB:CC:DD:EE:FF -w /root/wifi.txt"),
        )
        self.assertIn(
            "está abierta",
            self.run_command("aircrack-ng -b FF:EE:DD:CC:BB:AA -w /root/wifi.txt"),
        )
        self.run_command("touch /root/vacio.txt")
        self.assertIn(
            "el archivo de wordlist está vacío",
            self.run_command("aircrack-ng -b AA:BB:CC:DD:EE:FF -w /root/vacio.txt"),
        )

    def test_wifi_tools_read_the_vm_wifi_model(self):
        self.shell.vm.wifi_networks.append({
            'ssid': 'Nueva-Red',
            'bssid': '99:88:77:66:55:44',
            'channel': 3,
            'encryption': 'WPA2',
            'cipher': 'CCMP',
            'auth': 'PSK',
            'mb': 54,
            'pwr': -60,
            'beacons': 10,
            'data': 20,
            'data_per_sec': 0,
            'password': 'clave-nueva',
            'stations': [],
        })
        listing = self.run_command("airodump-ng --bssid 99:88:77:66:55:44")
        self.assertIn("Nueva-Red", listing)
        self.assertNotIn("Casa-Gomez", listing)
        self.assertIn("1 redes, 0 estaciones", listing)
        self.run_command("echo otra > /root/nueva.txt")
        self.run_command("echo clave-nueva >> /root/nueva.txt")
        cracked = self.run_command("aircrack-ng -b 99:88:77:66:55:44 -w /root/nueva.txt")
        self.assertIn("KEY FOUND! [ clave-nueva ]", cracked)
        self.assertIn("2/2 keys tested", cracked)

    def test_exploit_only_succeeds_on_open_ports(self):
        success = self.run_command("exploit log4shell")
        self.assertIn("CVE-2021-44228", success)
        self.assertIn("Conexión inversa", success)
        closed = self.run_command("exploit vsftpd_234_backdoor")
        self.assertIn("no es vulnerable", closed)
        self.assertNotIn("Conexión inversa", closed)
        unknown = self.run_command("exploit inventado")
        self.assertIn("no encontrado", unknown)
        remote = self.run_command("exploit shellshock 8.8.8.8")
        self.assertIn("no está en la simulación", remote)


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
