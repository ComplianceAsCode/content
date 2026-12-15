#!/bin/bash
# platform = Ubuntu 24.04,Ubuntu 26.04
# packages = linux-base
# variables = var_accounts_passwords_pam_faillock_root_unlock_time=60

{{{ bash_enable_pam_faillock_directly_in_pam_files() }}}

printf '%s\n' 'unlock_time = 900' 'root_unlock_time = 900' 'root_unlock_time = 30' > "{{{ pam_faillock_conf_path }}}"
