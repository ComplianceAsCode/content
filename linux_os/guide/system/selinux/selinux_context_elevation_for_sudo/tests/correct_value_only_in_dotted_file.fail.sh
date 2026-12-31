#!/bin/bash

# platform = multi_platform_all
# packages = sudo
# remediation = none

sed -i '/TYPE=\|ROLE=/d' /etc/sudoers
find /etc/sudoers.d -type f -exec sed -i '/TYPE=\|ROLE=/d' {} +

# @includedir skips file names that contain a dot, so sudo does not apply this line
echo '%wheel ALL=(ALL) TYPE=sysadm_t ROLE=sysadm_r ALL' > /etc/sudoers.d/01-complianceascode.conf
