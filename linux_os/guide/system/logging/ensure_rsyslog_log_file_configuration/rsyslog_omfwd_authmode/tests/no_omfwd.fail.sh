#!/bin/bash
# remediation = none
# packages = rsyslog,rsyslog-openssl,openssl{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

# No modern forwarding action is available for this rule to remediate.
. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture tls || exit 1
