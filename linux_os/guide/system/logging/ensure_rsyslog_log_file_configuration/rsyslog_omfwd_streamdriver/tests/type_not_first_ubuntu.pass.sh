#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# rsyslog takes the parameters in any order

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(protocol="tcp" Target="remote.system.com" port="6514" type="omfwd" StreamDriver="gtls" StreamDriverMode="1")
EOF
