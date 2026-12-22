#!/bin/bash

# this file prepares unified test environment used by other scenarios
# These should be tuned per product to match defaults

{{% if product in ["ol9", "ol10", "rhel9", "rhel10", "sle15", "sle16", "slmicro6"] %}}
LOGIND_CONF_DROPIN_FILE="/etc/systemd/logind.conf.d/oscap-idle-sessions.conf"
mkdir -p /etc/systemd/logind.conf.d/
# make sure the drop-in configuration is removed if it exists
for config_file in /etc/systemd/logind.conf.d/*.conf
do
    [[ -f "$config_file" ]] || continue
    sed -i '/^.*StopIdleSessionSec.*$/d' "$config_file"
done
{{% endif %}}
LOGIND_CONF_FILE="/etc/systemd/logind.conf"
# clean up
if [[ -f "$LOGIND_CONF_FILE" ]]; then
    sed -i '/^.*StopIdleSessionSec.*$/d' "$LOGIND_CONF_FILE"
fi
