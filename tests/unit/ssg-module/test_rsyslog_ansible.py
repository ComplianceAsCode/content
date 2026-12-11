"""Exercise rendered rsyslog remediations without accessing host configuration."""

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

import pytest
import yaml

import ssg.jinja


REPO_ROOT = Path(__file__).resolve().parents[3]
RULE_DIR = (REPO_ROOT / 'linux_os/guide/system/logging/'
            'ensure_rsyslog_log_file_configuration')
CRON = 'rsyslog_cron_logging'
RULES = [
    (CRON, 'cron.*', '/var/log/cron', 'action', ''),
    ('rsyslog_encrypt_offload_actionsendstreamdriverauthmode',
     '$ActionSendStreamDriverAuthMode', 'x509/name', 'action', 'StreamDriverAuthMode'),
    ('rsyslog_encrypt_offload_actionsendstreamdrivermode',
     '$ActionSendStreamDriverMode', '1', 'action', 'StreamDriverMode'),
    ('rsyslog_encrypt_offload_defaultnetstreamdriver',
     '$DefaultNetstreamDriver', 'gtls', 'global', 'DefaultNetstreamDriver'),
]
KEEP = '# Keep this comment\nlocal0.* /var/log/local\n'


def render_tasks(rule):
    source = RULE_DIR / rule / 'ansible/shared.yml'
    return yaml.safe_load(ssg.jinja.process_file(str(source), {
        'rule_title': rule, 'msg': rule, 'product': 'rhel8',
    }))


def write_config(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o755)
    path.write_text(content)
    path.chmod(0o644)


def snapshot(config):
    return {str(path.relative_to(config)): (
        path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns,
    ) for path in config.rglob('*') if path.is_file()}


def run_tasks(tmp_path, rule, restart=False, check=False):
    executable = shutil.which('ansible-playbook')
    if executable is None:
        pytest.skip('ansible-playbook is required for rendered remediation tests')
    config = tmp_path / 'config'
    tasks = render_tasks(rule)
    for task in tasks:
        if 'ansible.builtin.service' in task:
            # Preserve the real restart condition, but never manage a host service.
            del task['ansible.builtin.service']
            task['ansible.builtin.debug'] = {'msg': 'Requested rsyslog restart'}
            task['changed_when'] = True
            task['register'] = 'rsyslog_test_restart'
    if rule == CRON:
        tasks.append({
            'name': 'Check Whether a Restart Was Requested',
            'ansible.builtin.assert': {
                'that': ['rsyslog_test_restart is changed' if restart
                         else 'rsyslog_test_restart is not changed'],
            },
        })
    # Rebase every configuration path, including paths inside loop expressions.
    playbook = yaml.safe_dump([{
        'hosts': 'localhost', 'gather_facts': False, 'connection': 'local', 'become': False,
        'vars': {'ansible_python_interpreter': shlex.quote(sys.executable)}, 'tasks': tasks,
    }], sort_keys=False).replace('/etc/rsyslog', str(config / 'rsyslog'))
    playbook_path = tmp_path / 'rsyslog-test.yml'
    playbook_path.write_text(playbook)
    ansible_config = tmp_path / 'ansible.cfg'
    ansible_config.write_text('[defaults]\n')
    environment = dict(os.environ, ANSIBLE_NOCOLOR='1', ANSIBLE_STDOUT_CALLBACK='default',
                       ANSIBLE_FORCE_COLOR='0',
                       ANSIBLE_LOCAL_TEMP=str(tmp_path / 'ansible-local'),
                       ANSIBLE_REMOTE_TEMP=str(tmp_path / 'ansible-remote'),
                       ANSIBLE_CONFIG=str(ansible_config))
    command = [executable, '-i', 'localhost,', str(playbook_path)]
    if check:
        command.append('--check')
    result = subprocess.run(command, env=environment, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
    assert result.returncode == 0, result.stdout
    recap = re.search(r'localhost\s+: ok=\d+\s+changed=(\d+)', result.stdout)
    assert recap is not None, result.stdout
    return int(recap.group(1))


def noncompliant_config(tmp_path, rule, parameter, value, block_type, pattern):
    config = tmp_path / 'config'
    main = config / 'rsyslog.conf'
    fragments = config / 'rsyslog.d'
    selector = 'cron.* ' if rule == CRON else ''
    assignment = '{}="wrong"'.format(pattern) if pattern else 'type="omfile"'
    # A quoted ')' and a comment containing ')' must not end the block early.
    one_line = '{}{}({} name="quoted)paren")\n'.format(selector, block_type, assignment)
    multiline = ('{}{}(\n  name=\'quoted(paren)\' # Ignore this )\n'
                 '  {}\n)\n').format(selector, block_type.upper(), assignment)
    wrong_legacy = '{} wrong\n'.format(parameter)
    wildcard = '*.* /var/log/cron\n' if rule == CRON else ''
    write_config(main, one_line + KEEP + multiline + wrong_legacy + wildcard)
    write_config(fragments / 'forward.conf', multiline + KEEP + one_line + wrong_legacy + wildcard)
    write_config(fragments / 'nested/forward.conf', one_line + KEEP)
    # Non-.conf files must not be subjected to RainerScript cleanup.
    write_config(fragments / 'notes.txt', one_line + KEEP)
    canonical = '{} {}\n'.format(parameter, value)
    return config, canonical


@pytest.mark.parametrize('rule,parameter,value,block_type,pattern', RULES)
def test_rsyslog_remediation_is_idempotent(tmp_path, rule, parameter, value, block_type, pattern):
    config, canonical = noncompliant_config(tmp_path, rule, parameter, value, block_type, pattern)
    ignored = (config / 'rsyslog.d/notes.txt').read_bytes()
    assert run_tasks(tmp_path, rule, restart=(rule == CRON)) > 0
    assert (config / 'rsyslog.d/forward.conf').read_text() == KEEP
    assert (config / 'rsyslog.d/nested/forward.conf').read_text() == KEEP
    assert (config / 'rsyslog.d/notes.txt').read_bytes() == ignored
    if rule == CRON:
        assert (config / 'rsyslog.conf').read_text() == KEEP
        assert (config / 'rsyslog.d/cron.conf').read_text() == canonical
    else:
        assert (config / 'rsyslog.conf').read_text() == KEEP + canonical
    after_first = snapshot(config)
    assert run_tasks(tmp_path, rule) == 0
    assert snapshot(config) == after_first


@pytest.mark.parametrize('location', ['rsyslog.conf', 'rsyslog.d/cron.conf'])
def test_cron_preserves_compliant_config(tmp_path, location):
    config = tmp_path / 'config'
    write_config(config / 'rsyslog.conf', KEEP)
    (config / 'rsyslog.d').mkdir(exist_ok=True, mode=0o755)
    write_config(config / location, KEEP + 'cron.*\t/var/log/cron\n')
    before = snapshot(config)
    assert run_tasks(tmp_path, CRON) == 0
    assert snapshot(config) == before


def test_cron_restarts_for_cleanup_without_insertion(tmp_path):
    config = tmp_path / 'config'
    canonical = KEEP + 'cron.* /var/log/cron\n'
    write_config(config / 'rsyslog.conf', canonical + '*.* /var/log/cron\n')
    write_config(config / 'rsyslog.d/old.conf',
                 'cron.* action(type="omfile" file="/var/log/old")\n' + KEEP)
    assert run_tasks(tmp_path, CRON, restart=True) > 0
    assert (config / 'rsyslog.conf').read_text() == canonical
    assert (config / 'rsyslog.d/old.conf').read_text() == KEEP
    assert not (config / 'rsyslog.d/cron.conf').exists()
    assert run_tasks(tmp_path, CRON) == 0


@pytest.mark.parametrize('conflict', ['rsyslog.conf', 'rsyslog.d/old.conf'])
def test_cron_restarts_when_canonical_symlink_needs_only_conflict_cleanup(tmp_path, conflict):
    config = tmp_path / 'config'
    write_config(config / 'rsyslog.conf', KEEP)
    write_config(config / conflict, KEEP + 'cron.* /var/log/old\n')
    external = tmp_path / 'external.conf'
    canonical = KEEP + 'cron.* /var/log/cron\n'
    write_config(external, canonical)
    (config / 'rsyslog.d').mkdir(exist_ok=True, mode=0o755)
    link = config / 'rsyslog.d/cron.conf'
    link.symlink_to(external)
    # macOS permits changing symlink modes. Avoid a metadata change masking a
    # missed restart when only another file's conflicting setting is removed.
    if hasattr(os, 'lchmod'):
        os.lchmod(str(link), 0o644)
    target_before = (external.read_bytes(), external.stat().st_mtime_ns)

    assert run_tasks(tmp_path, CRON, restart=True) > 0
    assert (config / conflict).read_text() == KEEP
    assert link.is_symlink()
    assert (external.read_bytes(), external.stat().st_mtime_ns) == target_before
    after_first = snapshot(config)
    assert run_tasks(tmp_path, CRON) == 0
    assert snapshot(config) == after_first
    assert (external.read_bytes(), external.stat().st_mtime_ns) == target_before


@pytest.mark.parametrize('rule,parameter,value,block_type,pattern', RULES)
def test_rsyslog_remediation_check_mode(tmp_path, rule, parameter, value, block_type, pattern):
    config, _ = noncompliant_config(tmp_path, rule, parameter, value, block_type, pattern)
    before = snapshot(config)
    assert run_tasks(tmp_path, rule, restart=(rule == CRON), check=True) > 0
    assert snapshot(config) == before


@pytest.mark.parametrize('rule,parameter,value,block_type,pattern', RULES)
def test_rainerscript_pattern_boundaries(rule, parameter, value, block_type, pattern):
    task = next(t for t in render_tasks(rule) if 'ansible.builtin.replace' in t)
    expression = task['ansible.builtin.replace']['regexp']
    selector = 'cron.* ' if rule == CRON else ''
    assignment = '{}="wrong"'.format(pattern) if pattern else 'type="omfile"'
    targeted = '{}{}({} name="escaped\\\"paren)")\n'.format(selector, block_type, assignment)
    if pattern:
        unrelated = ('{}(name="{}=quoted" # {}="commented")\n'
                     '  name2=\'keep (this)\'\n)\n').format(block_type, pattern, pattern)
    else:
        unrelated = 'local1.* action(type="omfile" file="/var/log/local1")\n'
    assert re.sub(expression, '', targeted + KEEP + unrelated) == KEEP + unrelated
    # A later block's parameter must not make an earlier unrelated block match.
    assert re.sub(expression, '', unrelated + targeted + KEEP) == unrelated + KEEP
    # Files may end immediately after a block rather than with a newline.
    assert re.sub(expression, '', targeted.rstrip('\n')) == ''
