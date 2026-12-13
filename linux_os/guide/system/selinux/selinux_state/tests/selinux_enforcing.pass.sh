#!/bin/bash
# profiles = xccdf_org.ssgproject.content_profile_C2S, xccdf_org.ssgproject.content_profile_ospp

SELINUX_FILE='/etc/selinux/config'
touch "$SELINUX_FILE"

if grep -s '^[[:space:]]*SELINUX' $SELINUX_FILE; then
	sed -i 's/^\([[:space:]]*SELINUX[[:space:]]*=[[:space:]]*\).*/\1enforcing/' $SELINUX_FILE
else
	echo 'SELINUX=enforcing' >> $SELINUX_FILE
fi

# The rule now also checks the runtime SELinux mode, so make the running mode
# match the on-disk configuration. setenforce only exists and takes effect where
# SELinux is enabled at runtime; on test backends without it (containers without
# SELinux, non-SELinux distributions) the rule is not applicable, so do not let a
# missing or failing setenforce abort the scenario setup.
if command -v setenforce >/dev/null 2>&1; then
	setenforce 1 2>/dev/null || true
fi
