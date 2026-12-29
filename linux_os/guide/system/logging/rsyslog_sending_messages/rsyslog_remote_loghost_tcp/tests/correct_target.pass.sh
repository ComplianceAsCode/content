#!/bin/bash
# packages = rsyslog
# variables = rsyslog_remote_loghost_address=loghost.invalid

{{{ setup_rsyslog_remote_tls() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action(type="omfwd" target="loghost.invalid" protocol="tcp" port="6514")
EOF
