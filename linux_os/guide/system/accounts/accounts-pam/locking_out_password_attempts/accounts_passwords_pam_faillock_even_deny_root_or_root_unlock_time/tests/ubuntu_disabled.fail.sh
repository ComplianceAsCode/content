#!/bin/bash
# platform = Ubuntu 24.04,Ubuntu 26.04
# packages = linux-base
# variables = var_accounts_passwords_pam_faillock_root_unlock_time=60

printf '%s\n' 'unlock_time = 900' 'even_deny_root' > "{{{ pam_faillock_conf_path }}}"
