#!/bin/bash
# packages = rsyslog
# variables = rsyslog_remote_loghost_address=remote.system.com

{{% if product == "rhel10" %}}
{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd" target="remote.system.com" protocol="tcp")') }}}
{{% else %}}
{{{ setup_rsyslog_remote_loghost("*.* @@192.168.122.1:5000") }}}
{{% endif %}}
