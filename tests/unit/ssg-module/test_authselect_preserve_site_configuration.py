"""Verify integrity precedes mutation using a controlled authselect backend."""
import json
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


@pytest.fixture
def remediation(tmp_path):
    state = tmp_path / "state.json"
    executable = tmp_path / "bin/authselect"
    executable.parent.mkdir()
    executable.write_text("#!" + os.path.realpath(sys.executable) + "\n" + r"""
import json, os, sys
from pathlib import Path
path=Path(os.environ['AUTHSELECT_STATE'])
s=json.loads(path.read_text());args=sys.argv[1:];s['calls'].append(args);rc=0
if args==['check']:
    rc=0 if s['managed'] and not s['modified'] else 1
elif args==['current']:
    print('Profile ID: sssd\nEnabled features:')
    for feature in s['features']:print('- '+feature)
elif args==['current','--raw']:
    rc=0 if s['managed'] else 1
    print('sssd '+' '.join(s['features']))
elif args and args[0]=='select':
    s['modified']=False
elif args and args[0]=='enable-feature':
    s['features'].append(args[1])
elif args and args[0]=='apply-changes':
    pass
else:
    raise SystemExit('Unexpected authselect call: '+repr(args))
path.write_text(json.dumps(s));sys.exit(rc)
""")
    executable.chmod(0o755)
    rule=ROOT / "linux_os/guide/system/accounts/accounts-pam/locking_out_password_attempts/account_password_pam_faillock_password_auth/ansible/shared.yml"
    tasks=yaml.safe_load(process_file(str(rule),{"product":"rhel8","rule_title":"Regression","rule_id":"regression"}))
    for task in tasks:
        if task.get('ansible.builtin.stat',{}).get('path')=='/usr/bin/authselect':
            task['ansible.builtin.stat']['path']=str(executable)
    play=tmp_path/'play.yml'
    play.write_text(yaml.safe_dump([{'hosts':'localhost','connection':'local','gather_facts':False,
        'vars':{'ansible_python_interpreter':os.path.realpath(sys.executable)},
        'environment':{'PATH':str(executable.parent)+os.pathsep+os.environ['PATH'],'AUTHSELECT_STATE':str(state)},
        'tasks':tasks}],sort_keys=False))
    config=tmp_path/'ansible.cfg'
    config.write_text('[defaults]\n')
    def run(initial=None):
        if initial is not None:
            state.write_text(json.dumps(dict(initial,calls=[])))
        result=subprocess.run([ANSIBLE,'-i','localhost,',str(play)],text=True,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90,
            env=dict(os.environ,ANSIBLE_CONFIG=str(config),ANSIBLE_NOCOLOR='1',
                ANSIBLE_LOCAL_TEMP=str(tmp_path/'local'),ANSIBLE_REMOTE_TEMP=str(tmp_path/'remote')))
        changes=re.findall(r'changed=(\d+)',result.stdout)
        return result.returncode,int(changes[-1]) if changes else -1,json.loads(state.read_text()),result.stdout
    return run


@pytest.mark.parametrize('managed,modified',[(True,True),(False,False)])
def test_invalid_profile_is_preserved_before_any_mutation(remediation, managed, modified):
    rc,changed,state,output=remediation({'managed':managed,'modified':modified,'features':[]})
    assert rc!=0 and 'integrity check failed' in output,output
    assert state['managed']==managed and state['modified']==modified
    assert state['calls']==[['check']]


@pytest.mark.parametrize('features',[[],['with-faillock']])
def test_valid_profile_enables_only_missing_feature(remediation, features):
    rc,changed,state,output=remediation({'managed':True,'modified':False,'features':features})
    assert rc==0,output
    assert state['features']==['with-faillock']
    assert not any(c[0]=='select' for c in state['calls'])
    assert (changed>0)==(not features)
    rc,changed,state,output=remediation()
    assert rc==0 and changed==0,output
