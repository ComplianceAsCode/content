#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# A ) inside a comment doesn't end the action

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" # TLS settings :)
    StreamDriver="gtls" StreamDriverMode="1")
EOF
