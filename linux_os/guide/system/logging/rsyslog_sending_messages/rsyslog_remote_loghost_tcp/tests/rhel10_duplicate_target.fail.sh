#!/bin/bash
# remediation = none
# platform = Red Hat Enterprise Linux 10
# packages = rsyslog{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

# This prerequisite requires explicit site configuration before remediation.
. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture plain || exit 1

cat >> "$RSYSLOG_CONF" <<'EOF'
action(target="remote.system.com" target="other.example" protocol="tcp" type="omfwd")
EOF
