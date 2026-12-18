#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu
# remediation = none

# A manual edit that repeats the pam_unix.so line in common-auth. pam-auth-update won't
# overwrite locally modified files, so the remediation can't fix this.

DEBIAN_FRONTEND=noninteractive pam-auth-update --enable unix
sed -i '/^auth\s.*pam_unix\.so/p' /etc/pam.d/common-auth
