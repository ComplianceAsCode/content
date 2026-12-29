#!/bin/bash
# packages = rsyslog,rsyslog-openssl,python3
# variables = rsyslog_remote_loghost_address=loghost.invalid

{{{ setup_rsyslog_remote_tls() }}}

# A compliant second action must not hide anonymous authentication on the first.
cat >> "$RSYSLOG_CONF" <<'EOF'
action(type="omfwd" protocol="tcp" target="loghost.invalid" port="6514"
       StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode="anon")
action(type="omfwd" protocol="tcp" target="loghost.invalid" port="6515"
       StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode="x509/name"
       StreamDriverPermittedPeers="loghost.invalid")
EOF
