#!/bin/bash
# packages = audit
# variables = var_auditd_space_left_action=email|exec|single|halt

# auditd won't start when exec has no script path
. $SHARED/auditd_utils.sh
prepare_auditd_test_enviroment
set_parameters_value /etc/audit/auditd.conf "space_left_action" "exec"
