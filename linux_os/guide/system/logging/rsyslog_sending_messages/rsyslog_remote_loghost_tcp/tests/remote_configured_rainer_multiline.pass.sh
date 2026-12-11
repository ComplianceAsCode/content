#!/bin/bash
# packages = rsyslog{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

{{% if product == "rhel10" %}}
. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture plain || exit 1

cat >> "$RSYSLOG_CONF" <<'EOF'
*.* action(type="omfwd"
queue.type="linkedlist"
queue.filename="example_fwd"
action.resumeRetryCount="-1"
queue.saveOnShutdown="on"
target="remote.system.com"
port="30514"
protocol="tcp")
EOF
{{% else %}}
{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd"\nqueue.type="linkedlist"\nqueue.filename="example_fwd"\naction.resumeRetryCount="-1"\nqueue.saveOnShutdown="on"\ntarget="192.168.122.1"\nport="30514"\nprotocol="tcp")') }}}
{{% endif %}}

{{% if product == "rhel10" %}}
# A positive scan fixture must also be accepted by the native parser.
rsyslogd -N1 -f "$RSYSLOG_CONF"
{{% endif %}}
