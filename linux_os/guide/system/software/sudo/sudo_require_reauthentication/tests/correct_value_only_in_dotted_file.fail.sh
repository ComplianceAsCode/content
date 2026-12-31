#!/bin/bash
# packages = sudo
# variables = var_sudo_timestamp_timeout=3

{{% if product in [ 'opensuse16', 'sle16', 'slmicro6' ] %}}
touch /etc/sudoers
{{% endif %}}
sed -i '/timestamp_timeout/d' /etc/sudoers
find /etc/sudoers.d -type f -exec sed -i '/timestamp_timeout/d' {} +

# @includedir skips file names that contain a dot, so sudo does not apply this line
echo "Defaults timestamp_timeout=3" > /etc/sudoers.d/00-complianceascode-test.conf
