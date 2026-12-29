#!/bin/bash
# packages = rsyslog,rsyslog-openssl,python3
# variables = rsyslog_remote_loghost_address=loghost.invalid

{{{ setup_rsyslog_remote_tls() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action(type="omfwd" target="loghost.invalid" protocol="tcp" port="6514"
       StreamDriver="ossl" tls="on" tls.authmode="x509/name"
       tls.permittedpeer="loghost.invalid")
EOF
