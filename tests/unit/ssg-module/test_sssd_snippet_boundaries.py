"""Exercise rendered Ansible remediation against disposable configuration files."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ssg.jinja import process_file

ROOT = Path(__file__).resolve().parents[3]
ANSIBLE = shutil.which("ansible-playbook")
pytestmark = pytest.mark.skipif(ANSIBLE is None, reason="ansible-playbook required")


def render(rule, tmp_path):
    context = {
        "product": "rhel8", "product_dir": str(ROOT / "products/rhel8"),
        "rule_title": "Regression", "rule_id": "regression", "pkg_system": "rpm",
        "chrony_conf_path": "/etc/chrony.conf", "chrony_d_path": "/etc/chrony.d",
        "uid_min": 1000, "nobody_uid": 65534, "dynamic_uid_min": 61184, "dynamic_uid_max": 65519,
    }
    data = process_file(str(ROOT / rule), context)
    data = data.replace("/etc/", str(tmp_path / "etc") + "/")
    data = data.replace("/var/log/", str(tmp_path / "logs") + "/")
    return [t for t in yaml.safe_load(data) if not isinstance(t, str) or not t.startswith("(xccdf-var ")]


def execute(tasks, tmp_path, variables=None, check=False):
    variables = dict(variables or {}, ansible_python_interpreter=os.path.realpath(sys.executable))
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "vars": variables, "tasks": tasks}]
    path = tmp_path / "play.yml"
    path.write_text(yaml.safe_dump(play, sort_keys=False))
    command = [ANSIBLE, "-i", "localhost,", str(path)]
    if check:
        command.append("--check")
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")
    env = dict(os.environ, ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR="1",
               ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"), ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote"))
    result = subprocess.run(command, env=env, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=90)
    assert result.returncode == 0, result.stdout
    return int(re.findall(r"changed=(\d+)", result.stdout)[-1])


@pytest.mark.parametrize("rule, option, value", [
    ("sssd_enable_smartcards", "pam_cert_auth", "True"),
    ("sssd_offline_cred_expiration", "offline_credentials_expiration", "1"),
])
@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_snippet_preserves_sections_and_neighbors(tmp_path, rule, option, value, line_ending):
    snippet = tmp_path / "etc/sssd/conf.d/local.conf"
    snippet.parent.mkdir(parents=True)
    original = "[sssd]\nservices = nss, pam\n[pam]\n%s = 0\npam_verbosity = 2\n# %s = ignored\n" % (option, option)
    original = original.replace("\n", line_ending)
    snippet.write_bytes(original.encode())
    tasks = render("linux_os/guide/services/sssd/" + rule + "/ansible/shared.yml", tmp_path)
    tasks = [t for t in tasks if t.get("register") == "sssd_conf_d_files" or "ansible.builtin.replace" in t]
    assert execute(tasks, tmp_path, check=True) > 0
    assert snippet.read_bytes() == original.encode()
    assert execute(tasks, tmp_path) > 0
    result = snippet.read_bytes().decode().replace("\r\n", "\n")
    assert "[sssd]\nservices = nss, pam\n[pam]\n" in result
    assert option + " = " + value in result
    assert "pam_verbosity = 2\n# " + option + " = ignored" in result
    assert execute(tasks, tmp_path) == 0
