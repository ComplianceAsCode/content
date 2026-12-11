"""Exercise SSH activation decisions with real Ansible file modules.

Parser validation and service commands are harmless observers. These tests do
not start a daemon or claim native SSH/systemd acceptance.
"""
from pathlib import Path
import importlib.util
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

import ssg.jinja


class SshReloadSymlinkTests(unittest.TestCase):
    def setUp(self):
        if not importlib.util.find_spec("ansible"):
            self.skipTest("ansible-core is required")
        self.true = shutil.which("true")
        if not self.true:
            self.skipTest("a POSIX true command is required")
        previous_environment = ssg.jinja._jinja_env
        self.addCleanup(setattr, ssg.jinja, "_jinja_env", previous_environment)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.trace = self.root / "service-requests"

    def prepare(self, distributed=True, symlink=True, active=True,
                basename="00-complianceascode-hardening.conf"):
        dropins = self.root / "sshd_config.d"
        dropins.mkdir()
        config = self.root / "sshd_config"
        self.managed = dropins / basename if distributed else config
        if distributed:
            config.write_text("Include " + str(dropins) + "/*.conf\n")
        if symlink:
            self.target = self.root / "configuration-target"
            self.target.write_text("PermitRootLogin yes\n")
            self.managed.symlink_to(self.target)
        else:
            self.target = self.managed
            self.target.write_text("PermitRootLogin yes\n")
        template = self.root / "rule.jinja"
        template.write_text(
            '{{{ ansible_sshd_set(parameter="PermitRootLogin", value="no", '
            'config_is_distributed="' + ("true" if distributed else "false")
            + '", config_basename="' + basename + '", rule_title="SSH") }}}')
        ssg.jinja._jinja_env = None
        rendered = ssg.jinja.process_file(str(template), {
            "product": "rhel9" if distributed else "rhel8",
            "sshd_main_config_file": str(config),
            "sshd_config_dir": str(dropins),
            "sshd_config_base_dir": str(self.root),
            "sshd_hardening_config_basename": "00-complianceascode-hardening.conf",
        })
        tasks = yaml.safe_load(rendered)
        observer = self.root / "observe_service.py"
        observer.write_text(
            "import sys\n"
            "event, state, trace = sys.argv[1:]\n"
            "with open(trace, 'a') as stream:\n"
            "    stream.write(event + '\\n')\n"
            "sys.exit(3 if event == 'is-active' and state == 'inactive' else 0)\n")

        def adapt_validation(items):
            for task in items:
                module = task.get("ansible.builtin.lineinfile", {})
                if "validate" in module:
                    module["validate"] = shlex.quote(self.true) + " %s"
                adapt_validation(task.get("block", []))

        adapt_validation(tasks)
        activation = next(task for task in tasks if task["name"].endswith(
            "Activate changed SSH configuration"))
        for task, event in zip(activation["block"],
                               ("is-active", "validate", "reload")):
            task["ansible.builtin.command"]["argv"] = [
                sys.executable, str(observer), event,
                "active" if active else "inactive", str(self.trace),
            ]
        self.playbook = self.root / "play.yml"
        self.playbook.write_text(yaml.safe_dump([{
            "hosts": "localhost", "connection": "local",
            "gather_facts": False,
            "vars": {"ansible_python_interpreter": sys.executable},
            "tasks": tasks,
        }], sort_keys=False))

    def run_playbook(self, check=False):
        if self.trace.exists():
            self.trace.unlink()
        command = [sys.executable, "-m", "ansible.cli.playbook",
                   "-i", "localhost,", str(self.playbook)]
        if check:
            command.append("--check")
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=120,
            env=dict(os.environ, ANSIBLE_NOCOLOR="1",
                     ANSIBLE_LOCAL_TEMP=str(self.root / "ansible-local"),
                     ANSIBLE_REMOTE_TEMP=str(self.root / "ansible-remote")))
        self.assertEqual(result.returncode, 0, result.stdout)
        requests = self.trace.read_text().splitlines() if self.trace.exists() else []
        return result.stdout, requests

    def assert_changed_then_stable(self, symlink=True, active=True):
        output, requests = self.run_playbook()
        self.assertEqual(self.target.read_text(), "PermitRootLogin no\n")
        self.assertEqual(self.managed.is_symlink(), symlink)
        self.assertEqual(requests, ["is-active", "validate", "reload"]
                         if active else ["is-active"], output)
        output, requests = self.run_playbook()
        self.assertEqual(requests, [], output)
        self.assertRegex(output, r"localhost\s+:.*changed=0\b")
        self.assertEqual(self.managed.is_symlink(), symlink)

    def test_symlinked_managed_dropin_activates(self):
        self.prepare()
        self.assert_changed_then_stable()

    def test_symlinked_main_config_activates(self):
        self.prepare(distributed=False)
        self.assert_changed_then_stable()

    def test_symlinked_custom_dropin_activates(self):
        self.prepare(basename="10-custom-hardening.conf")
        self.assert_changed_then_stable()

    def test_regular_managed_dropin_still_activates(self):
        self.prepare(symlink=False)
        self.assert_changed_then_stable(symlink=False)

    def test_symlinked_dropin_check_mode_does_not_activate(self):
        self.prepare()
        output, requests = self.run_playbook(check=True)
        self.assertEqual(requests, [], output)
        self.assertEqual(self.target.read_text(), "PermitRootLogin yes\n")
        self.assertTrue(self.managed.is_symlink())

    def test_symlinked_dropin_preserves_inactive_service(self):
        self.prepare(active=False)
        self.assert_changed_then_stable(active=False)


if __name__ == "__main__":
    unittest.main()
