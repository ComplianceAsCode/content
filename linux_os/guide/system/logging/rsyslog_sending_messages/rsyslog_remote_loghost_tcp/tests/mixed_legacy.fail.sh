#!/bin/bash
# packages = rsyslog
# variables = rsyslog_remote_loghost_address=loghost.invalid
# remediation = none

# Transport and destination selection require site configuration.
{{{ setup_rsyslog_remote_tls() }}}

cat >> "$RSYSLOG_CONF" <<'EOF'
action(type="omfwd" target="loghost.invalid" protocol="tcp")
*.* @@other.invalid:6514
EOF
