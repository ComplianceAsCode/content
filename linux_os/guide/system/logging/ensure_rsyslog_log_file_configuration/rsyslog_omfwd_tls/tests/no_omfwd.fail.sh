#!/bin/bash
# packages = rsyslog
# remediation = none

# A missing destination is a site prerequisite. Do not invent a forwarding action.
{{{ setup_rsyslog_remote_tls() }}}
