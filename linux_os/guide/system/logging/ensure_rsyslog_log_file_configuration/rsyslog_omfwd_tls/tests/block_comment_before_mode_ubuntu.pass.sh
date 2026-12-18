#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# A setting right after a /* */ comment counts

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" /* TLS */StreamDriverMode="1")
EOF
