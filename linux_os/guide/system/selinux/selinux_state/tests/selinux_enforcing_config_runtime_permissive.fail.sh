#!/bin/bash
# profiles = xccdf_org.ssgproject.content_profile_C2S, xccdf_org.ssgproject.content_profile_ospp
# remediation = none

# On-disk configuration requests enforcing, but the running mode has been
# switched to permissive (for example with "setenforce 0", or by booting with
# "enforcing=0"). Mandatory Access Control is off even though the config file
# still says enforcing. This must be reported as a finding.

SELINUX_FILE='/etc/selinux/config'
touch "$SELINUX_FILE"

if grep -s '^[[:space:]]*SELINUX' $SELINUX_FILE; then
	sed -i 's/^\([[:space:]]*SELINUX[[:space:]]*=[[:space:]]*\).*/\1enforcing/' $SELINUX_FILE
else
	echo 'SELINUX=enforcing' >> $SELINUX_FILE
fi

setenforce 0
