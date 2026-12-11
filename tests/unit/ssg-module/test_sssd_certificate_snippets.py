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


def test_certificate_settings_follow_precedence_without_losing_options(tmp_path):
    pytest.importorskip("ansible")
    directory = tmp_path / "etc/sssd/conf.d"
    directory.mkdir(parents=True)
    (directory.parent / "sssd.conf").write_text("[sssd]\nservices = nss, pam\n")
    late = directory / "zz-local.conf"
    late.write_text("[sssd]\ncertificate_verification = no_ocsp, no_verification, ocsp_default_responder=http://127.0.0.1/ocsp, soft_crl\n[pam]\npam_verbosity = 2\n")
    tasks = render("linux_os/guide/services/sssd/sssd_certificate_verification/ansible/shared.yml", tmp_path)
    first = next(i for i, t in enumerate(tasks) if t.get("name") == "Find SSSD configuration snippets")
    tasks = tasks[first:]
    variables = {"var_sssd_certificate_verification_digest_function": "sha512"}
    assert execute(tasks, tmp_path, variables) > 0
    canonical = (directory / "certificate_verification.conf").read_text()
    assert "no_ocsp" not in canonical and "no_verification" not in canonical
    assert "ocsp_dgst=sha512" in canonical
    assert "ocsp_default_responder=http://127.0.0.1/ocsp" in canonical and "soft_crl" in canonical
    assert "certificate_verification" not in late.read_text()
    assert "pam_verbosity = 2" in late.read_text()
    assert not (directory / "*.conf").exists()
    assert execute(tasks, tmp_path, variables) == 0


def test_certificate_settings_with_snippets_only(tmp_path):
    directory = tmp_path / "etc/sssd/conf.d"
    directory.mkdir(parents=True)
    snippet = directory / "site.conf"
    original = ("[sssd]\ndomains = example.test\n"
                "certificate_verification = no_ocsp, ocsp_default_responder=http://ocsp.example.test/, soft_crl\n"
                "[domain/example.test]\nid_provider = ldap\n")
    snippet.write_text(original)
    snippet.chmod(0o600)
    tasks = render("linux_os/guide/services/sssd/sssd_certificate_verification/ansible/shared.yml", tmp_path)
    variables = {"var_sssd_certificate_verification_digest_function": "sha512"}
    assert execute(tasks, tmp_path, variables, check=True) > 0
    assert snippet.read_text() == original
    assert not (directory.parent / "sssd.conf").exists()
    assert execute(tasks, tmp_path, variables) > 0
    canonical = (directory / "certificate_verification.conf").read_text()
    assert "no_ocsp" not in canonical
    assert "ocsp_dgst=sha512" in canonical
    assert "ocsp_default_responder=http://ocsp.example.test/" in canonical and "soft_crl" in canonical
    assert "certificate_verification" not in snippet.read_text()
    assert not (directory.parent / "sssd.conf").exists()
    assert execute(tasks, tmp_path, variables) == 0


def test_initial_sssd_configuration_check_mode(tmp_path):
    tasks = render("linux_os/guide/services/sssd/sssd_certificate_verification/ansible/shared.yml", tmp_path)
    variables = {"var_sssd_certificate_verification_digest_function": "sha512"}
    assert execute(tasks, tmp_path, variables, check=True) > 0
    assert not (tmp_path / "etc").exists()
    assert execute(tasks, tmp_path, variables) > 0
    assert (tmp_path / "etc/sssd/sssd.conf").exists()
    assert "ocsp_dgst=sha512" in (tmp_path / "etc/sssd/conf.d/certificate_verification.conf").read_text()
    assert execute(tasks, tmp_path, variables) == 0
