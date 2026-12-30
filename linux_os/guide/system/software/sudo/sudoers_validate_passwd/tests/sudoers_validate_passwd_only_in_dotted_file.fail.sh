#!/bin/bash
# platform = SUSE Linux Enterprise 15,multi_platform_almalinux,multi_platform_fedora,multi_platform_ol,multi_platform_opensuse,multi_platform_rhel,multi_platform_slmicro
# packages = sudo

{{% if product in [ 'opensuse16', 'sle16', 'slmicro6' ] %}}
touch /etc/sudoers
{{% endif %}}
sed -i -E '/^Defaults !?(targetpw|rootpw|runaspw)$/d' /etc/sudoers
find /etc/sudoers.d -type f -exec sed -i -E '/^Defaults !?(targetpw|rootpw|runaspw)$/d' {} +

# @includedir skips file names that contain a dot, so sudo does not apply these lines
{
    echo 'Defaults !targetpw'
    echo 'Defaults !rootpw'
    echo 'Defaults !runaspw'
} > /etc/sudoers.d/00-complianceascode.conf
