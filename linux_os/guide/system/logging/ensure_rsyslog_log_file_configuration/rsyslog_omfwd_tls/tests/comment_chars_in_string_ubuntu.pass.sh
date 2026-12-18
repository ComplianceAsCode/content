#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# A # or ) inside a string doesn't start a comment or end the action

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(type="omfwd" name="fwd#1)\"a\"" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" StreamDriverMode="1")
EOF
