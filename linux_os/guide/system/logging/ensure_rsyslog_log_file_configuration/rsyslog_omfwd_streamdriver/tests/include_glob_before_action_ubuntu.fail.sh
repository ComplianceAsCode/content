#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# The /* of a legacy include glob doesn't start a comment

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<'EOF'
$IncludeConfig /etc/rsyslog.d/extra/*.conf
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriverMode="1")
EOF
