#!/bin/bash
# platform = Red Hat Enterprise Linux 10
# packages = rsyslog
# variables = rsyslog_remote_loghost_address=remote.system.com

{{{ setup_rsyslog_common() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action(target="remote.system.com" protocol="tcp" type="omfwd")
if $programname == "app" then @@remote.system.com:6514
EOF
