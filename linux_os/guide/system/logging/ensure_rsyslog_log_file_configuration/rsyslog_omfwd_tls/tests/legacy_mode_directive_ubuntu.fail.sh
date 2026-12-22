#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none
# The legacy directive doesn't apply to RainerScript actions, which send plain text

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<'EOF'
$ActionSendStreamDriverMode 1
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls")
EOF
