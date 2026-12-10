#!/bin/bash
# variables = rsyslog_remote_loghost_address=remote.system.com

{{{ setup_rsyslog_remote_tls() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action(target="remote.system.com" protocol="tcp" type="omfwd" StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
action(target="remote.system.com" protocol="tcp" type="omfwd" StreamDriver="ossl" StreamDriverMode="1" tls="off" StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
EOF
