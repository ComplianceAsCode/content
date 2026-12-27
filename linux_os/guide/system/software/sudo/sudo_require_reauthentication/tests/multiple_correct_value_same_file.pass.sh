#!/bin/bash
# platform = Red Hat Enterprise Linux 8,Red Hat Enterprise Linux 9
# packages = sudo
# variables = var_sudo_timestamp_timeout=3

# every setting line has the right value, so the check passes on a repeated line
sed -i '/timestamp_timeout/d' /etc/sudoers
echo "Defaults timestamp_timeout=3" >> /etc/sudoers
echo "Defaults timestamp_timeout=3" >> /etc/sudoers
