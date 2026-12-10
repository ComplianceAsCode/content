#!/bin/bash
# packages = rsyslog,rsyslog-openssl,openssl{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture tls || exit 1

cat >> "$RSYSLOG_CONF" <<'EOF'
action(target="remote.system.com" protocol="tcp" type="omfwd" StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode=/* retain */"x509/name" StreamDriverPermittedPeers="remote.system.com")
# then @@comment.example
EOF

# A positive scan fixture must also be accepted by the native parser.
rsyslogd -N1 -f "$RSYSLOG_CONF"
