#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<'EOF'
*.* action(
    type="omfwd"
    protocol="tcp"
    Target="remote.system.com"
    port="6514"
    StreamDriver="gtls"
)
EOF
