#!/bin/bash
# platform = multi_platform_all
# packages = sudo

{{% if product in [ 'opensuse16', 'sle16', 'slmicro6' ] %}}
touch /etc/sudoers
{{% endif %}}
sed -i '/^[[:space:]]*Defaults.*\buse_pty\b/d' /etc/sudoers
find /etc/sudoers.d -type f -exec sed -i '/^[[:space:]]*Defaults.*\buse_pty\b/d' {} +

# @includedir skips file names that contain a dot, so sudo does not apply this line
echo "Defaults use_pty" > /etc/sudoers.d/enable_use_pty.conf
