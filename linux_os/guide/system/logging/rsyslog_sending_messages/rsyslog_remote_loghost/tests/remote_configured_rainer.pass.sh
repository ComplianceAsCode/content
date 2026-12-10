#!/bin/bash
# packages = rsyslog
# variables = rsyslog_remote_loghost_address=remote.system.com

{{% if product == "rhel10" %}}
{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd" queue.type="linkedlist" queue.filename="example_fwd" action.resumeRetryCount="-1" queue.saveOnShutdown="on" target="remote.system.com" port="30514" protocol="tcp")') }}}
{{% else %}}
{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd" queue.type="linkedlist" queue.filename="example_fwd" action.resumeRetryCount="-1" queue.saveOnShutdown="on" target="192.168.122.1" port="30514" protocol="tcp")') }}}
{{% endif %}}
