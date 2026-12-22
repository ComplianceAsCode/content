#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu

# A commented copy of the pam_unix.so line doesn't count.

DEBIAN_FRONTEND=noninteractive pam-auth-update --enable unix
sed -i '/^auth\s.*pam_unix\.so/{p;s/^/# /}' /etc/pam.d/common-auth
