#!/bin/bash
# platform = multi_platform_rhel
# remediation = none

# A second active line counts even when its control isn't one this rule accepts
{{{ bash_ensure_pam_module_line_unix_enable(["password-auth", "system-auth"], ["auth", "account", "password", "session"]) }}}
echo "session optional pam_unix.so" >> /etc/pam.d/system-auth
