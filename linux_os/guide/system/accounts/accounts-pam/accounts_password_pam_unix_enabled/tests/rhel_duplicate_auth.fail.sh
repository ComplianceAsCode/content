#!/bin/bash
# platform = multi_platform_rhel
# remediation = none

# Repeat the pam_unix.so line in the auth section of system-auth
{{{ bash_ensure_pam_module_line_unix_enable(["password-auth", "system-auth"], ["auth", "account", "password", "session"]) }}}
sed -i --follow-symlinks '/^\s*auth\s\+\(required\|sufficient\)\s\+pam_unix\.so/p' /etc/pam.d/system-auth
