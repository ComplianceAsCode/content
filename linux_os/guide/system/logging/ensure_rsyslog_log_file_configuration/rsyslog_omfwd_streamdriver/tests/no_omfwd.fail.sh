#!/bin/bash
# remediation = none
# packages = rsyslog
# platform = multi_platform_almalinux,multi_platform_debian,multi_platform_fedora,multi_platform_ol,multi_platform_rhel,multi_platform_sle

# A missing destination is a site prerequisite. Do not invent a forwarding action.
{{{ setup_rsyslog_remote_tls() }}}
