#!/bin/bash
# variables = rsyslog_remote_loghost_address=remote.system.com

{{{ setup_rsyslog_remote_tls() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action(target="remote.system.com" protocol="tcp" type="omfwd" StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode=/* retain */"x509/name" StreamDriverPermittedPeers="remote.system.com")
# then @@comment.example
EOF
