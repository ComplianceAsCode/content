#!/bin/bash
# packages = audit
# variables = var_auditd_space_left_action=email|exec|single

# auditd allows leading spaces, so the indented bare exec stops it
. $SHARED/auditd_utils.sh
prepare_auditd_test_enviroment
sed -i '/^[[:blank:]]*space_left_action\b/Id' /etc/audit/auditd.conf
echo '  space_left_action = exec' >> /etc/audit/auditd.conf
