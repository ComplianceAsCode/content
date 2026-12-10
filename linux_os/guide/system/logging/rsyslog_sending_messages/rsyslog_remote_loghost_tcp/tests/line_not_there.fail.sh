#!/bin/bash
# packages = rsyslog{{% if product == "rhel10" %}},python3{{% endif %}}
{{% if product == "rhel10" %}}
# remediation = none
{{% endif %}}

{{% if product == "rhel10" %}}
# No active modern forwarding action is available to remediate.
. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture plain || exit 1
{{% else %}}
{{{ setup_rsyslog_common() }}}
sed -i "/^\*\.\*.*/d" "$RSYSLOG_CONF"
{{% endif %}}
