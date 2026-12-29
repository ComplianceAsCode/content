#!/bin/bash
# packages = sudo
# variables = var_sudo_timestamp_timeout=3

# Set Defaults timestamp_timeout in /etc/sudoers
if grep -q 'timestamp_timeout' /etc/sudoers; then
	sed -i 's/.*timestamp_timeout.*/Defaults timestamp_timeout=3/' /etc/sudoers
else
	echo "Defaults timestamp_timeout=3" >> /etc/sudoers
fi

# A single-parameter line and a list line in sudoers.d; the rule must pass after remediation
cat > /etc/sudoers.d/00-complianceascode-test.conf <<'SUDOERS'
Defaults timestamp_timeout=9
Defaults !visiblepw, timestamp_timeout=9
SUDOERS
