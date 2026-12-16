#!/bin/bash
# packages = audit
# variables = var_auditd_space_left_action=email|exec|single

# auditd reads every line, so the bare exec stops it although email follows
. $SHARED/auditd_utils.sh
prepare_auditd_test_enviroment
sed -i '/^[[:blank:]]*space_left_action\b/Id' /etc/audit/auditd.conf
echo 'space_left_action = exec' >> /etc/audit/auditd.conf
echo 'space_left_action = email' >> /etc/audit/auditd.conf
