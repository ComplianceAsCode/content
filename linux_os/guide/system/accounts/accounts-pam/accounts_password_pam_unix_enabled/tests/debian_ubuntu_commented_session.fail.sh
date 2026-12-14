#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu
# remediation = none

# A manual edit of common-session. pam-auth-update won't overwrite
# locally modified files, so the remediation can't fix this.

sed -i 's/^\(session\s\+required\s\+pam_unix\.so\)/# \1/' /etc/pam.d/common-session
