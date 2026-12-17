#!/bin/bash
# platform = Ubuntu 24.04,Ubuntu 26.04
# packages = linux-base
# variables = var_accounts_passwords_pam_faillock_root_unlock_time=60

{{{ bash_enable_pam_faillock_directly_in_pam_files() }}}

printf '%s\n' 'unlock_time = 900' 'even_deny_root' 'root_unlock_time = soon' 'root_unlock_time' \
    'root_unlock_time = 60 120' 'root_unlock_time = -1 # note' > "{{{ pam_faillock_conf_path }}}"
