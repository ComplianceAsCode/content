#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none

# CIS Ubuntu 26.04 6.1.2.9 fails a system that forwards nothing, and there's no
# target to forward to, so the fix can't add one.
{{{ setup_rsyslog_remote_tls() }}}
