#!/bin/bash

# this file prepares unified test environment used by other scenarios
# These should be tuned per product to match defaults

{{% if product in ["ol9", "ol10", "rhel9", "rhel10", "sle15", "sle16", "slmicro6"] %}}
LOGIND_CONF_DROPIN_FILE="/etc/systemd/logind.conf.d/oscap-idle-sessions.conf"
mkdir -p /etc/systemd/logind.conf.d/
# make sure the drop-in configuration is removed if it exists
sed -i '/^.*StopIdleSessionSec.*$/d' "/etc/systemd/logind.conf.d/*"
{{% endif %}}
LOGIND_CONF_FILE="/etc/systemd/logind.conf"

