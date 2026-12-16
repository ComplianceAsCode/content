#!/bin/bash
# packages = audit

# emails isn't an action auditd knows
. $SHARED/auditd_utils.sh
prepare_auditd_test_enviroment
set_parameters_value /etc/audit/auditd.conf "space_left_action" "emails"
