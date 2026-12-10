"""Exercise audit enable normalization without loading rules into a kernel."""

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
SOURCE = (ROOT / "linux_os/guide/auditing/auditd_configure_rules/"
          "audit_rules_immutable/ansible/shared.yml")
WATCH = "-w /preserved -p wa -k preserved"
pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("ansible") is None, reason="ansible-core is required")


@pytest.fixture(scope="module")
def tasks():
    variables = ssg.jinja.load_macros({"product": "rhel8", "rule_title": "Audit immutability"})
    rendered = yaml.safe_load(ssg.jinja.process_file(str(SOURCE), variables))
    allowed = {"find", "lineinfile", "stat", "slurp", "set_fact", "file"}
    for task in rendered:
        modules = {name[len("ansible.builtin."):] for name in task
                   if name.startswith("ansible.builtin.")}
        assert modules and modules <= allowed, task
    return rendered


def prepare(tmp_path, contents):
    audit = tmp_path / "audit"
    (audit / "rules.d").mkdir(parents=True)
    paths = (audit / "audit.rules", audit / "rules.d/immutable.rules")
    for path, content in zip(paths, contents):
        if content is not None:
            path.write_text(content)
            path.chmod(0o600)
    return paths


def apply(tmp_path, tasks, check=False):
    # Change only the filesystem root. Preserve actual task/module arguments,
    # conditions and loops; the whitelist above prevents audit service calls.
    rendered = yaml.safe_dump(tasks).replace("/etc/audit", str(tmp_path / "audit"))
    playbook = [{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "become": False,
        "vars": {"ansible_python_interpreter": shlex.quote(sys.executable)},
        "tasks": yaml.safe_load(rendered),
    }]
    play = tmp_path / "play.yml"
    play.write_text(yaml.safe_dump(playbook))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")
    env = os.environ.copy()
    env.update({
        "ANSIBLE_CONFIG": str(config), "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0", "ANSIBLE_STDOUT_CALLBACK": "default",
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "ansible-local"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "ansible-remote"),
    })
    args = [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", str(play)]
    if check:
        args.append("--check")
    result = subprocess.run(args, env=env, universal_newlines=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=120)
    output = result.stdout
    number = len(list(tmp_path.glob("run-*.log")))
    (tmp_path / ("run-{}.log".format(number))).write_text(output)
    assert result.returncode == 0, output
    recap = re.search(r"localhost\s+:.*changed=(\d+).*failed=0", output)
    assert recap, output
    return int(recap.group(1))


def directives(path):
    return [line.strip() for line in path.read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def assert_canonical(paths):
    for path in paths:
        lines = directives(path)
        assert [line for line in lines if line.startswith("-e")] == ["-e 2"]
        assert lines[-1] == "-e 2"


@pytest.mark.parametrize("markers", [
    ("-e 2", "-e 2"),
    ("-e2", "-e2"),
    ("-e2", "-e 2"),
    (" \t-e\t2 \t", "-e  2"),
], ids=["spaced", "compact", "mixed-compact-spaced", "tabs"])
def test_valid_terminal_markers_are_preserved(tmp_path, tasks, markers):
    contents = [WATCH + "\n" + marker + "\n# Keep this comment\n\n" for marker in markers]
    paths = prepare(tmp_path, contents)
    before = [path.read_bytes() for path in paths]
    assert apply(tmp_path, tasks) == 0
    assert [path.read_bytes() for path in paths] == before
    assert apply(tmp_path, tasks) == 0


@pytest.mark.parametrize("initial", [
    "-e2\n-e2\n" + WATCH + "\n",
    "-e2\n" + WATCH + "\n-e 2\n",
    "-e0\n" + WATCH + "\n",
    "-e1\n" + WATCH + "\n",
    "-e2\n" + WATCH + "\n",
    "-e 0\n" + WATCH + "\n-e 2\n",
], ids=["duplicate-compact", "mixed-compact-spaced", "compact-disabled",
        "compact-enabled", "compact-before-rule", "duplicate-spaced"])
def test_repair_enable_directives(tmp_path, tasks, initial):
    paths = prepare(tmp_path, [initial, initial])
    assert apply(tmp_path, tasks) > 0
    assert_canonical(paths)
    for path in paths:
        assert WATCH in directives(path)
    assert apply(tmp_path, tasks) == 0
    assert_canonical(paths)


def test_compact_directives_in_other_files_are_removed(tmp_path, tasks):
    paths = prepare(tmp_path, ["-e 2\n", "-e 2\n"])
    other = tmp_path / "audit/rules.d/99-neighbor.rules"
    other.write_text("# Keep neighbor\n-e0\n-e1\n-e2\n-e 0\n-e 1\n-e 2\n" + WATCH + "\n")
    other.chmod(0o600)
    assert apply(tmp_path, tasks) > 0
    assert other.read_text() == "# Keep neighbor\n" + WATCH + "\n"
    assert_canonical(paths)
    assert apply(tmp_path, tasks) == 0


@pytest.mark.parametrize("initial", [None, ""], ids=["missing", "empty"])
def test_missing_immutability_is_added(tmp_path, tasks, initial):
    paths = prepare(tmp_path, [initial, initial])
    assert apply(tmp_path, tasks) > 0
    assert_canonical(paths)
    assert apply(tmp_path, tasks) == 0


def test_compact_check_mode_preserves_files(tmp_path, tasks):
    initial = "-e2\n" + WATCH + "\n-e 2\n"
    paths = prepare(tmp_path, [initial, initial])
    before = [path.read_bytes() for path in paths]
    assert apply(tmp_path, tasks, check=True) > 0
    assert [path.read_bytes() for path in paths] == before
    assert apply(tmp_path, tasks) > 0
    assert_canonical(paths)
    assert apply(tmp_path, tasks, check=True) == 0
    assert apply(tmp_path, tasks) == 0
