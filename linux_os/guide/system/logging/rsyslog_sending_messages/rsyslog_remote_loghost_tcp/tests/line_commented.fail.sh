#!/bin/bash
# packages = rsyslog{{% if product == "rhel10" %}},python3{{% endif %}}
{{% if product == "rhel10" %}}
# remediation = none
{{% endif %}}

{{% if product == "rhel10" %}}
# No active modern forwarding action is available to remediate.
. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture plain || exit 1
printf '%s\n' '# *.* @@remote.system.com:6514' >> "$RSYSLOG_CONF"
{{% else %}}
{{{ setup_rsyslog_remote_loghost("# *.* @@192.168.122.1:5000") }}}
{{% endif %}}
