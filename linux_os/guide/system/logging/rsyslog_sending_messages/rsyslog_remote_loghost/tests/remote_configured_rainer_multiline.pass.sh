#!/bin/bash
# packages = rsyslog
# variables = rsyslog_remote_loghost_address=remote.system.com

{{% if product == "rhel10" %}}
{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd"\nqueue.type="linkedlist"\nqueue.filename="example_fwd"\naction.resumeRetryCount="-1"\nqueue.saveOnShutdown="on"\ntarget="remote.system.com"\nport="30514"\nprotocol="tcp")') }}}
{{% else %}}
{{{ setup_rsyslog_remote_loghost('*.* action(type="omfwd"\nqueue.type="linkedlist"\nqueue.filename="example_fwd"\naction.resumeRetryCount="-1"\nqueue.saveOnShutdown="on"\ntarget="192.168.122.1"\nport="30514"\nprotocol="tcp")') }}}
{{% endif %}}
