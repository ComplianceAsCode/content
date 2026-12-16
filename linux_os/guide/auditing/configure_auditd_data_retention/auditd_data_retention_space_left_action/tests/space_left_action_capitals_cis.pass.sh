#!/bin/bash
# packages = audit
# variables = var_auditd_space_left_action=email|exec|single

# auditd accepts the key in capitals
. $SHARED/auditd_utils.sh
prepare_auditd_test_enviroment
sed -i '/^[[:blank:]]*space_left_action\b/Id' /etc/audit/auditd.conf
echo 'SPACE_LEFT_ACTION = email' >> /etc/audit/auditd.conf
