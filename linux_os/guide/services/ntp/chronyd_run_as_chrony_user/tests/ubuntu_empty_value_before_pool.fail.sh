#!/bin/bash
# packages = chrony
# platform = multi_platform_ubuntu

# The fix must keep the pool line that follows the bare user line
printf 'user\npool ntp.ubuntu.com iburst\n' > /etc/chrony/chrony.conf
