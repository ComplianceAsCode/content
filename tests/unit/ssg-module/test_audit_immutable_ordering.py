"""Run audit remediations together without accessing the host audit configuration."""

import importlib.util
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

import pytest
import yaml

import ssg.jinja


ROOT = Path(__file__).resolve().parents[3]
AUDIT_RULES = ROOT / "linux_os/guide/auditing/auditd_configure_rules"
pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("ansible") is None, reason="ansible-core is required")


@pytest.fixture(scope="module")
def remediations():
    variables = ssg.jinja.load_macros({"product": "rhel8", "rule_title": "Audit ordering"})

    def rule(name):
        path = AUDIT_RULES / name / "ansible/shared.yml"
        return yaml.safe_load(ssg.jinja.process_file(str(path), variables))

    # Exercise both shared writer families and both audit configuration formats.
    # Use the immutable key to exercise writers sharing immutable.rules as well.
    writers = rule("audit_rules_immutable_login_uids")
    for loader in ("augenrules", "auditctl"):
        watch = variables["ansible_audit_{}_add_watch_rule".format(loader)]
        writers.extend(yaml.safe_load(watch(
            path="/var/log/audit-test", permissions="wa", key="immutable",
            style="legacy", rule_title="Audit ordering")))
        syscall = variables["ansible_audit_{}_add_syscall_rule".format(loader)]
        for calls in (["mount"], ["mount", "umount2"]):
            writers.extend(yaml.safe_load(syscall(
                action_arch_filters="-a always,exit -F arch=b64",
                auid_filters="-F auid>=1000 -F auid!=unset", syscalls=calls,
                key="immutable", syscall_grouping=["mount", "umount2"])))
    return rule("audit_rules_immutable"), writers


def prepare_audit_tree(tmp_path, loader, content):
    audit = tmp_path / "audit"
    (audit / "rules.d").mkdir(parents=True)
    for path in (audit / "audit.rules", audit / "rules.d/immutable.rules"):
        path.write_text(content)
        path.chmod(0o600)
    services = tmp_path / "systemd"
    services.mkdir()
    (services / "auditd.service").write_text(
        "[Service]\nExecStartPost=-/sbin/{}\n".format(loader))
    return audit


def assert_file_only_tasks(tasks):
    allowed = {"find", "set_fact", "lineinfile", "stat", "slurp", "file"}
    for task in tasks:
        if "block" in task:
            assert_file_only_tasks(task["block"])
        else:
            modules = {key[len("ansible.builtin."):] for key in task
                       if key.startswith("ansible.builtin.")}
            assert modules and modules <= allowed, task


def run_remediations(tmp_path, tasks, check=False, variables=None):
    assert_file_only_tasks(tasks)
    # Rewrite only file roots in the actual rendered tasks, preserving task order,
    # conditions, loops and module arguments. No audit service is started or loaded.
    task_text = yaml.safe_dump(tasks)
    task_text = task_text.replace("/etc/audit", str(tmp_path / "audit"))
    task_text = task_text.replace("/usr/lib/systemd/system", str(tmp_path / "systemd"))
    playbook = [{
        "hosts": "localhost",
        "connection": "local",
        "gather_facts": False,
        "become": False,
        "vars": dict(variables or {}, ansible_python_interpreter=shlex.quote(sys.executable)),
        "tasks": yaml.safe_load(task_text),
    }]
    path = tmp_path / "playbook.yml"
    path.write_text(yaml.safe_dump(playbook))
    ansible_config = tmp_path / "ansible.cfg"
    ansible_config.write_text("[defaults]\n")
    env = os.environ.copy()
    env.update({
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0",
        "ANSIBLE_STDOUT_CALLBACK": "default",
        "ANSIBLE_CONFIG": str(ansible_config),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "ansible-local"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "ansible-remote"),
    })
    command = [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", str(path)]
    if check:
        command.append("--check")
    completed = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               universal_newlines=True, timeout=120)
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output
    recap = re.search(r"localhost\s+:.*changed=(\d+).*failed=0", output)
    assert recap, output
    return int(recap.group(1))


def directives(path):
    return [line.strip() for line in path.read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def assert_immutable_last(audit):
    for path in (audit / "audit.rules", audit / "rules.d/immutable.rules"):
        lines = directives(path)
        assert lines[-1] == "-e 2", (path.name, lines)
        assert sum(bool(re.match(r"-e\s", line)) for line in lines) == 1
        assert any("-w /var/log/audit-test" in line for line in lines)
        assert any("-S mount" in line and re.search(r"(?: -S |,)umount2", line)
                   for line in lines)


@pytest.mark.parametrize("loader", ["auditctl", "augenrules"])
@pytest.mark.parametrize("initial", [
    "",  # Immutability and audit rules are all initially absent.
    "-e 2\n# Keep trailing comments\n",
    "-e 2\n-w /existing -p wa -k existing\n-e 1\n",  # Invalid order and duplicate -e.
], ids=["missing", "immutable-present", "incorrect-order"])
def test_combined_audit_remediations_are_idempotent(tmp_path, remediations, loader, initial):
    audit = prepare_audit_tree(tmp_path, loader, initial)
    other_rules = audit / "rules.d/99-other.rules"
    other_rules.write_text("-e 0\n-w /preserved -p wa -k preserved\n")
    other_rules.chmod(0o600)
    immutable, writers = remediations
    tasks = immutable + writers  # Reproduce immutability running before other writers.

    assert run_remediations(tmp_path, tasks) > 0
    assert_immutable_last(audit)
    loginuid_file = audit / ("audit.rules" if loader == "auditctl" else "rules.d/immutable.rules")
    assert "--loginuid-immutable" in directives(loginuid_file)
    assert directives(other_rules) == ["-w /preserved -p wa -k preserved"]
    if "existing" in initial:
        assert "-w /existing -p wa -k existing" in directives(audit / "audit.rules")

    assert run_remediations(tmp_path, tasks) == 0
    assert_immutable_last(audit)


@pytest.mark.parametrize("loader", ["auditctl", "augenrules"])
@pytest.mark.parametrize("initial", ["", "-e 2\n", "-e2\n", " \t-e\t2 \t\n"],
                         ids=["missing", "spaced", "compact", "tabs"])
def test_audit_writers_do_not_enable_disabled_immutability(
        tmp_path, remediations, loader, initial):
    audit = prepare_audit_tree(tmp_path, loader, initial)
    immutable, writers = remediations
    tasks = [{"name": "Disabled immutable control", "block": immutable, "when": False}] + writers

    assert run_remediations(tmp_path, tasks) > 0
    for path in (audit / "audit.rules", audit / "rules.d/immutable.rules"):
        lines = directives(path)
        markers = [line for line in lines if re.fullmatch(r"-e[ \t]*2", line)]
        assert markers == ([initial.strip()] if initial else [])
        if initial:
            assert lines[-1] == initial.strip()
    assert run_remediations(tmp_path, tasks) == 0


def test_audit_ordering_check_mode(tmp_path, remediations):
    audit = prepare_audit_tree(tmp_path, "augenrules", "-e 2\n")
    immutable, writers = remediations
    tasks = immutable + writers
    before = {path: path.read_bytes() for path in audit.rglob("*.rules")}

    assert run_remediations(tmp_path, tasks, check=True) > 0
    assert {path: path.read_bytes() for path in audit.rglob("*.rules")} == before
    assert run_remediations(tmp_path, tasks) > 0
    assert_immutable_last(audit)
    assert run_remediations(tmp_path, tasks, check=True) == 0


def render_audit_source(relative_path, product="rhel8", **extra_variables):
    variables = ssg.jinja.load_macros(dict(
        extra_variables, product=product, rule_title="Audit ordering",
        uid_min="1000", auid="1000"))
    rendered = ssg.jinja.process_file(str(ROOT / relative_path), variables)
    # Supply selected XCCDF values through play variables in this standalone harness.
    rendered = re.sub(r'<sub idref="([^"]+)"\s*/>', r'{{ \1 }}', rendered)
    return yaml.safe_load(rendered)


@pytest.mark.parametrize("product", ["rhel8", "rhel9", "rhel10"])
@pytest.mark.parametrize("initial", ["", "-e 2\n", "-e2\n", " \t-e\t2 \t\n"],
                         ids=["missing", "spaced", "compact", "tabs"])
def test_handwritten_audit_writers_preserve_immutability(tmp_path, remediations, product, initial):
    audit = prepare_audit_tree(tmp_path, "augenrules", initial)
    immutable, _ = remediations
    tasks = list(immutable) if not initial else []
    shared_rules = ["audit_rules_cron_execution", "audit_rules_suid_privilege_function",
                    "audit_rules_suid_auid_privilege_function"]
    rule_paths = [AUDIT_RULES / name / "ansible/shared.yml" for name in shared_rules]
    if product == "rhel9":
        rule_paths.extend(AUDIT_RULES / "audit_login_events" / name / "ansible/rhel9.yml"
                          for name in ["audit_rules_login_events_faillock",
                                       "audit_rules_login_events_lastlog"])
    if product in ("rhel9", "rhel10"):
        rule_paths.extend(
            AUDIT_RULES / "audit_privileged_commands" / name / "ansible" / (product + ".yml")
            for name in ["audit_rules_privileged_commands_gpasswd",
                         "audit_rules_privileged_commands_passwd"])
    for path in rule_paths:
        # Service discovery and restarts are outside this file-order regression.
        # Supply those facts and run the actual set_fact and lineinfile tasks.
        rendered = render_audit_source(path.relative_to(ROOT), product)
        tasks.extend(task for task in rendered
                     if "ansible.builtin.set_fact" in task or "ansible.builtin.lineinfile" in task)
    privileged_path = AUDIT_RULES / (
        "audit_privileged_commands/audit_rules_privileged_commands/ansible/shared.yml")
    privileged = render_audit_source(privileged_path.relative_to(ROOT), product)
    tasks.extend(task for task in privileged if "block" in task)
    variables = {
        "ansible_architecture": "x86_64", "audit_arch": "b64",
        "ansible_facts": {"services": {"auditd.service": {"state": "stopped"}}},
        "check_rules_scripts_result": {"stdout": "auditctl augenrules"},
        "privileged_commands": ["/usr/bin/test-privileged"],
        "var_accounts_passwords_pam_faillock_dir": "/var/log/faillock",
    }

    assert run_remediations(tmp_path, tasks, variables=variables) > 0
    lines = directives(audit / "audit.rules")
    assert lines[-1] == (initial.strip() or "-e 2")
    assert any("-F path=/usr/bin/test-privileged" in line for line in lines)
    assert any("-S execve" in line for line in lines)
    assert run_remediations(tmp_path, tasks, variables=variables) == 0


@pytest.mark.parametrize("initial", ["", "-e 2\n", "-e2\n", " \t-e\t2 \t\n"],
                         ids=["missing", "spaced", "compact", "tabs"])
def test_failure_mode_writer_preserves_immutability(tmp_path, remediations, initial):
    audit = prepare_audit_tree(tmp_path, "augenrules", initial)
    immutable, _ = remediations
    source = AUDIT_RULES / "audit_rules_system_shutdown/ansible/shared.yml"
    rendered = render_audit_source(source.relative_to(ROOT))
    # The build replaces the xccdf-var placeholder with the selected value.
    writer = [task for task in rendered if isinstance(task, dict)]
    # Existing markers must be handled by the writer without normalization first.
    tasks = (list(immutable) if not initial else []) + writer
    variables = {"var_audit_failure_mode": "2"}
    paths = (audit / "audit.rules", audit / "rules.d/immutable.rules")
    original = [path.read_bytes() for path in paths]
    assert run_remediations(tmp_path, tasks, check=True, variables=variables) > 0
    assert [path.read_bytes() for path in paths] == original

    assert run_remediations(tmp_path, tasks, variables=variables) > 0
    for path in paths:
        assert directives(path) == ["-f 2", initial.strip() or "-e 2"]
    corrected = [path.read_bytes() for path in paths]
    # The separate remove/add behavior can report changes, but must retain order.
    run_remediations(tmp_path, writer, variables=variables)
    assert [path.read_bytes() for path in paths] == corrected
    if not initial or initial == "-e 2\n":
        assert run_remediations(tmp_path, immutable) == 0


@pytest.mark.parametrize("initial", ["-e 2\n", "-e2\n", " \t-e\t2 \t\n"],
                         ids=["spaced", "compact", "tabs"])
def test_syscall_events_template_preserves_existing_immutability(tmp_path, initial):
    audit = prepare_audit_tree(tmp_path, "augenrules", initial)
    targets = [audit / "rules.d/privileged.rules", audit / "rules.d/audit.rules"]
    for target in targets:
        target.write_text(initial)
        target.chmod(0o600)
    tasks = render_audit_source(
        "shared/templates/audit_rules_syscall_events/ansible.template", ATTR="chmod")
    variables = {"ansible_architecture": "x86_64"}
    assert run_remediations(tmp_path, tasks, variables=variables) > 0
    for target in targets:
        lines = directives(target)
        assert lines[-1] == initial.strip()
        assert len([line for line in lines if "-S chmod" in line]) == 2
    assert run_remediations(tmp_path, tasks, variables=variables) == 0
