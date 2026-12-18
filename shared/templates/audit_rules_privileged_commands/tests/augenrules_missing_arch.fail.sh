#!/bin/bash
# packages = audit
# platform = Red Hat Enterprise Linux 10,Oracle Linux 10

source common.sh

{{{ setup_augenrules_environment() }}}

echo "-a always,exit -F path={{{ PATH }}} ${perm_x} -F auid>={{{ auid }}} -F auid!=unset -k test_key" >> /etc/audit/rules.d/test_key.rules
echo "-a always,exit -F path={{{ PATH }}} ${perm_x} -F auid>={{{ auid }}} -F auid!=unset -k test_key" >> /etc/audit/rules.d/test_key.rules
