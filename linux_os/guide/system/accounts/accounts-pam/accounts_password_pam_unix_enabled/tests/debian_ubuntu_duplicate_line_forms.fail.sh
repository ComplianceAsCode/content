#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu
# remediation = none

# PAM also reads a line with a leading "-", an upper-case type, a continuation, no space after the
# control's brackets and a module path, so it counts as a second line. It's a manual edit, so
# pam-auth-update won't overwrite it.

DEBIAN_FRONTEND=noninteractive pam-auth-update --enable unix
printf '%s\n' '-SESSION \' '    [default=ignore]/usr/lib/security/pam_unix.so' >> /etc/pam.d/common-session
