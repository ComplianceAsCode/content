"""Shared remediations must be reachable through either STIG selector."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

from jinja2 import Environment
import yaml


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "ansible_playbook_to_role", ROOT / "utils/ansible_playbook_to_role.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class StigSelectorTests(unittest.TestCase):
    def convert(self, tags, when=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "rhel9-playbook-stig.yml"
        task = {"name": "Shared remediation", "debug": {"msg": "selected"}, "tags": tags}
        if when is not None:
            task["when"] = when
        path.write_text(yaml.safe_dump([{"hosts": "all", "tasks": [task]}]))
        converter = MODULE.PlaybookToRoleConverter(str(path))
        variables = converter.added_variables
        return converter.tasks_data[0].get("when", []), variables

    def test_either_stig_selects_shared_task(self):
        conditions, variables = self.convert([
            "DISA-STIG-RHEL-09-271020", "DISA-STIG-RHEL-09-271025",
            "medium_severity", "dconf_gnome_disable_automount_open"], ["package_installed"])
        env = Environment()
        env.filters["bool"] = bool
        for first, second, expected in [(False, False, False), (True, False, True),
                                        (False, True, True), (True, True, True)]:
            values = dict.fromkeys(variables, True)
            values.update(DISA_STIG_RHEL_09_271020=first,
                          DISA_STIG_RHEL_09_271025=second, package_installed=True)
            self.assertEqual(all(env.compile_expression(c)(**values) for c in conditions), expected)
        values["medium_severity"] = False
        self.assertFalse(all(env.compile_expression(c)(**values) for c in conditions))
        values["medium_severity"] = True
        values["package_installed"] = False
        self.assertFalse(all(env.compile_expression(c)(**values) for c in conditions))

    def test_single_selector_and_existing_condition_are_preserved(self):
        conditions, variables = self.convert(["DISA-STIG-RHEL-09-271020"], "package_installed")
        self.assertEqual(conditions, ["DISA_STIG_RHEL_09_271020 | bool", "package_installed"])
        self.assertEqual(variables, {"DISA_STIG_RHEL_09_271020"})

    def test_nonselectable_tags_do_not_add_conditions(self):
        conditions, variables = self.convert(["CCE-12345-6", "always"])
        self.assertEqual(conditions, [])
        self.assertEqual(variables, set())


if __name__ == "__main__":
    unittest.main()
