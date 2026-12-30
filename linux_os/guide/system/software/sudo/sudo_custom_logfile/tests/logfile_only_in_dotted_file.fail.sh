#!/bin/bash
# platform = multi_platform_all
# packages = sudo

{{% if product in [ 'opensuse16', 'sle16', 'slmicro6' ] %}}
touch /etc/sudoers
{{% endif %}}
sed -i '/^[[:space:]]*Defaults.*\blogfile\b/d' /etc/sudoers
find /etc/sudoers.d -type f -exec sed -i '/^[[:space:]]*Defaults.*\blogfile\b/d' {} +

# @includedir skips file names that contain a dot, so sudo does not apply this line
echo "Defaults logfile=/var/log/sudo.log" > /etc/sudoers.d/enable_logfile.conf
