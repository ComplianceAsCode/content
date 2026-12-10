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


def test_include_counts_are_boolean_and_idempotent(tmp_path):
    conf = tmp_path / "etc/chrony.d/site.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("server time.example.mil maxpoll 16\n")
    main = tmp_path / "etc/chrony.conf"
    main.write_text("pool pool.example maxpoll 16\n")
    tasks = render("linux_os/guide/services/ntp/chronyd_or_ntpd_set_maxpoll/ansible/shared.yml", tmp_path)
    variables = {"var_time_service_set_maxpoll": "10"}
    assert execute(tasks, tmp_path, variables, check=True) > 0
    assert "maxpoll 16" in conf.read_text()
    assert execute(tasks, tmp_path, variables) > 0
    assert "maxpoll 10" in conf.read_text()
    assert execute(tasks, tmp_path, variables) == 0
    conf.unlink()
    assert execute(tasks, tmp_path, variables) == 0
    conf.parent.rmdir()
    assert execute(tasks, tmp_path, variables) == 0
