#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none
# rsyslog ignores a setting inside /* */, so this action sends plain text

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" /* StreamDriverMode="1" */)
EOF
