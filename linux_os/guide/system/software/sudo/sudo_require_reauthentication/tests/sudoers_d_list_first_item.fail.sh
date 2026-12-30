#!/bin/bash
# packages = sudo
# variables = var_sudo_timestamp_timeout=3

# Set a wrong Defaults timestamp_timeout in /etc/sudoers
if grep -q 'timestamp_timeout' /etc/sudoers; then
	sed -i 's/.*timestamp_timeout.*/Defaults timestamp_timeout=-1/' /etc/sudoers
else
	echo "Defaults timestamp_timeout=-1" >> /etc/sudoers
fi

# timestamp_timeout first in a sudoers.d list; the rule must pass after remediation
echo "Defaults timestamp_timeout = +2.5 , use_pty" > /etc/sudoers.d/00-complianceascode-test.conf
