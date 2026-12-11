"""Exercise generated SSH remediation against conflicting and ignored includes."""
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


class SshIncludeCountTests(unittest.TestCase):
    def setUp(self):
        previous_environment = ssg.jinja._jinja_env
        self.addCleanup(setattr, ssg.jinja, '_jinja_env', previous_environment)

    def exercise(self, filename, content):
        sshd = shutil.which('sshd') or '/usr/sbin/sshd'
        keygen = shutil.which('ssh-keygen')
        if not Path(sshd).exists() or not keygen or not importlib.util.find_spec('ansible'):
            self.skipTest('OpenSSH server/client and ansible-core are required')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dropins = root / 'sshd_config.d'
            dropins.mkdir()
            config = root / 'sshd_config'
            key = root / 'host_key'
            subprocess.run([keygen, '-q', '-t', 'rsa', '-b', '2048', '-N', '',
                            '-f', str(key)], check=True)
            config.write_text('HostKey ' + str(key) + '\nInclude ' + str(dropins) + '/*.conf\n')
            (dropins / filename).write_text(content)
            template = root / 'rule.jinja'
            template.write_text('{{{ ansible_sshd_set(parameter="PermitRootLogin", value="no", '
                                'config_is_distributed="true", rule_title="SSH") }}}')
            # Each isolated fixture/product needs fresh macro-global substitutions.
            ssg.jinja._jinja_env = None
            rendered = ssg.jinja.process_file(str(template), {
                'product': 'rhel9', 'sshd_main_config_file': str(config),
                'sshd_config_dir': str(dropins), 'sshd_config_base_dir': str(root),
                'sshd_hardening_config_basename': '00-complianceascode-hardening.conf',
            })
            tasks = yaml.safe_load(rendered)

            def adapt_validation(items):
                for task in items:
                    module = task.get('ansible.builtin.lineinfile', {})
                    if 'validate' in module:
                        module['validate'] = (shlex.quote(sshd) + ' -t -h '
                                              + shlex.quote(str(key)) + ' -f %s')
                    adapt_validation(task.get('block', []))
            adapt_validation(tasks)
            play = root / 'play.yml'
            play.write_text(yaml.safe_dump([{
                'hosts': 'localhost', 'connection': 'local', 'gather_facts': False,
                'vars': {'ansible_python_interpreter': sys.executable}, 'tasks': tasks,
            }], sort_keys=False))
            command = [sys.executable, '-m', 'ansible.cli.playbook', '-i', 'localhost,', str(play)]
            for run in range(2):
                result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, timeout=120,
                                        env=dict(os.environ, ANSIBLE_NOCOLOR='1'))
                self.assertEqual(result.returncode, 0, result.stdout)
                effective = subprocess.run([sshd, '-T', '-f', str(config)], text=True,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.assertEqual(effective.returncode, 0, effective.stdout)
                self.assertIn('permitrootlogin no\n', effective.stdout)
                if run:
                    self.assertRegex(result.stdout, r'localhost\s+:.*changed=0\b')
            if filename.endswith('.bak'):
                self.assertEqual((dropins / filename).read_text(), content)

    def test_conflicting_lines_in_one_include_are_normalized(self):
        self.exercise('10-local.conf', 'PermitRootLogin yes\nPermitRootLogin no\n')

    def test_ignored_backup_does_not_satisfy_the_rule(self):
        self.exercise('old.conf.bak', 'PermitRootLogin no\n')


if __name__ == '__main__':
    unittest.main()
