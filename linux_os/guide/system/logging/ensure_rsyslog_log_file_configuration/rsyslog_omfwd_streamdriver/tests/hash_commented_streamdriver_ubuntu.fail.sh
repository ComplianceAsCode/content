#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# rsyslog ignores a setting after #

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514"
    # StreamDriver="gtls"
    StreamDriverMode="1")
EOF
