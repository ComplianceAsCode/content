#!/bin/bash
# platform = Red Hat Enterprise Linux 8,Red Hat Enterprise Linux 9
# packages = sudo
# variables = var_sudo_timestamp_timeout=3

# sudo applies the last setting, 9, so the check must not stop at the first line
sed -i '/timestamp_timeout/d' /etc/sudoers
echo "Defaults timestamp_timeout=3" >> /etc/sudoers
echo "Defaults timestamp_timeout=9" >> /etc/sudoers
