#!/bin/bash
# variables = rsyslog_remote_loghost_address=remote.system.com

{{{ setup_rsyslog_remote_tls() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action /* keyword comment */ (type="omfwd" target="remote.system.com" protocol="tcp" StreamDriver="ossl" StreamDriver.Name="ptcp" StreamDriverMode="1" StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
EOF
