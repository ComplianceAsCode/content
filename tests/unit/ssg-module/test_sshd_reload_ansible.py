"""Keep the SSH activation state probe next to its reload after profile assembly."""
from pathlib import Path
import tempfile
import unittest

import ssg.ansible
import ssg.jinja


class SshActivationGenerationTests(unittest.TestCase):
    def setUp(self):
        previous_environment = ssg.jinja._jinja_env
        self.addCleanup(setattr, ssg.jinja, '_jinja_env', previous_environment)

    def test_fresh_probe_survives_profile_assembly(self):
        for product in ('rhel8', 'rhel9', 'rhel10'):
            with self.subTest(product=product), tempfile.TemporaryDirectory() as directory:
                template = Path(directory) / 'rule.jinja'
                distributed = 'false' if product == 'rhel8' else 'true'
                template.write_text(
                    '{{{ ansible_sshd_set(parameter="PermitRootLogin", value="no", '
                    'config_is_distributed="' + distributed + '", rule_title="SSH") }}}')
                # Each isolated fixture/product needs fresh macro-global substitutions.
                ssg.jinja._jinja_env = None
                rendered = ssg.jinja.process_file(str(template), {
                    'product': product, 'sshd_main_config_file': '/etc/ssh/sshd_config',
                    'sshd_config_dir': '/etc/ssh/sshd_config.d',
                    'sshd_config_base_dir': '/etc/ssh',
                    'sshd_hardening_config_basename': '00-complianceascode-hardening.conf',
                })
                processor = ssg.ansible.AnsibleSnippetsProcessor([rendered])
                processor.process_snippets()
                tasks = processor.get_ansible_tasks()
                activation = next(task for task in tasks if task['name'].endswith(
                    'Activate changed SSH configuration'))
                commands = [task['ansible.builtin.command']['argv']
                            for task in activation['block']]
                # service_facts is hoisted by this real processor. The current
                # service state must instead be queried immediately before the
                # validation/reload pair, including on the first hardening run.
                self.assertEqual(commands[0], ['systemctl', 'is-active', 'sshd.service'])
                self.assertEqual(commands[1], ['/usr/sbin/sshd', '-t', '-f',
                                               '/etc/ssh/sshd_config'])
                self.assertEqual(commands[2], ['systemctl', 'reload', 'sshd.service'])
                self.assertIn('not ansible_check_mode', activation['when'])
                for task in activation['block'][1:]:
                    self.assertEqual(task['when'], '_sshd_service_state.rc == 0')


if __name__ == '__main__':
    unittest.main()
