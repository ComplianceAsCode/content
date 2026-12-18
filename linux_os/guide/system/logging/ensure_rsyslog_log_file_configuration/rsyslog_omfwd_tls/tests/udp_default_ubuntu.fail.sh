#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none
# omfwd defaults to UDP, which sends plain text even with gtls and StreamDriverMode="1"

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<'EOF'
*.* action(type="omfwd" Target="remote.system.com" port="6514" StreamDriver="gtls" StreamDriverMode="1")
EOF
