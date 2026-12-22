#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu
# remediation = none

# A second active line counts even when its control isn't one this rule accepts. It's a manual
# edit, so pam-auth-update won't overwrite it.

DEBIAN_FRONTEND=noninteractive pam-auth-update --enable unix
echo "session optional pam_unix.so" >> /etc/pam.d/common-session
