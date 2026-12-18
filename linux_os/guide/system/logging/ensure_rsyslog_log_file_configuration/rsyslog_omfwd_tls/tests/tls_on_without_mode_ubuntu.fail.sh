#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none
# rsyslog on Ubuntu doesn't know the tls parameter and sends plain text

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" tls="on")
EOF
