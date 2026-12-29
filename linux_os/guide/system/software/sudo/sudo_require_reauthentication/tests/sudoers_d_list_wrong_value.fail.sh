#!/bin/bash
# packages = sudo
# variables = var_sudo_timestamp_timeout=3

{{% if product in [ 'sle16', 'slmicro6' ] %}}
touch /etc/sudoers
{{% endif %}}
# Remove Defaults timestamp_timeout from sudoers
if grep -q 'timestamp_timeout' /etc/sudoers; then
	sed -i '/.*timestamp_timeout.*/d' /etc/sudoers
fi

# timestamp_timeout inside a sudoers.d list; the rule must pass after remediation
echo "Defaults use_pty,timestamp_timeout=9,logfile=/var/log/sudo.log" > /etc/sudoers.d/00-complianceascode-test.conf
