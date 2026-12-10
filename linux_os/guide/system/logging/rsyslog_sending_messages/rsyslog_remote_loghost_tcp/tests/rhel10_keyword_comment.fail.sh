#!/bin/bash
# platform = Red Hat Enterprise Linux 10
# remediation = none
# packages = rsyslog,rsyslog-openssl,openssl{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture tls || exit 1

# A valid action must not hide another action whose keyword/parenthesis syntax
# the native parser rejects. Such syntax requires explicit site correction.
cat >> "$RSYSLOG_CONF" <<'EOF'
action(type="omfwd" target="remote.system.com" protocol="tcp" port="6514" StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
action /* unsupported keyword comment */ (type="omfwd" target="remote.system.com" protocol="tcp" port="6514" StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
EOF
