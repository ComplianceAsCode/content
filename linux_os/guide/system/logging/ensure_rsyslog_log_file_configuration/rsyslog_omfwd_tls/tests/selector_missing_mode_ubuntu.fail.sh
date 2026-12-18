#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none
# StreamDriverMode defaults to 0, so rsyslog sends plain text despite gtls

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls")
EOF
