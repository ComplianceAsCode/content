#!/bin/bash
# platform = multi_platform_ubuntu
# packages = audit

echo "-w /bin/kmod -p x -k privileged" >> /etc/audit/audit.rules
{{{ setup_auditctl_environment() }}}
