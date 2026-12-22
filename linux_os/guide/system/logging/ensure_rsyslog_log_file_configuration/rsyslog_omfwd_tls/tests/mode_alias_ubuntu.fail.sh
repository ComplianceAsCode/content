#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none
# rsyslog on Ubuntu doesn't know the StreamDriver.Mode alias and sends plain text

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<'EOF'
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" StreamDriver.Mode="1")
EOF
