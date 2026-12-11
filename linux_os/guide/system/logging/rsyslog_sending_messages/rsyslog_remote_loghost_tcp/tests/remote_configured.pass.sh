#!/bin/bash
# packages = rsyslog{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

{{% if product == "rhel10" %}}
. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture plain || exit 1

{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd" target="remote.system.com" protocol="tcp")') }}}
{{% else %}}
{{{ setup_rsyslog_remote_loghost("*.* @@192.168.122.1:5000") }}}
{{% endif %}}

{{% if product == "rhel10" %}}
# A positive scan fixture must also be accepted by the native parser.
rsyslogd -N1 -f "$RSYSLOG_CONF"
{{% endif %}}
