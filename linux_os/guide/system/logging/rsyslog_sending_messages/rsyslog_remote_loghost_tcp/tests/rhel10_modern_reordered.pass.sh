#!/bin/bash
# platform = Red Hat Enterprise Linux 10
# packages = rsyslog{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture plain || exit 1

cat >> "$RSYSLOG_CONF" <<'EOF'
action(target="remote.system.com" protocol="tcp" type="omfwd")
EOF

{{% if product == "rhel10" %}}
# A positive scan fixture must also be accepted by the native parser.
rsyslogd -N1 -f "$RSYSLOG_CONF"
{{% endif %}}
