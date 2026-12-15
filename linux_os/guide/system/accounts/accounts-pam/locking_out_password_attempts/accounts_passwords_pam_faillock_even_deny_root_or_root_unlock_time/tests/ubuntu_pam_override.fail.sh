#!/bin/bash
# platform = Ubuntu 24.04,Ubuntu 26.04
# packages = linux-base
# variables = var_accounts_passwords_pam_faillock_root_unlock_time=60
# remediation = none

{{{ bash_enable_pam_faillock_directly_in_pam_files() }}}

printf '%s\n' 'unlock_time = 900' 'even_deny_root' 'root_unlock_time = 900' > "{{{ pam_faillock_conf_path }}}"

# pam-auth-update preserves hand-edited PAM stacks.
sed -i '/pam_faillock\.so authfail/s/$/ root_unlock_time=30/' /etc/pam.d/common-auth
