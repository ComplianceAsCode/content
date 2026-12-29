#!/bin/bash
# packages = rsyslog
# remediation = none
# variables = rsyslog_remote_loghost_address=remote.system.com

# A missing destination is a site prerequisite. Do not invent a forwarding action.
{{{ setup_rsyslog_remote_tls() }}}
