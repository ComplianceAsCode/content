#!/bin/bash
# platform = Red Hat Enterprise Linux 10
# packages = rsyslog,rsyslog-openssl,openssl{{% if product == "rhel10" %}},python3{{% endif %}}
# variables = rsyslog_remote_loghost_address=remote.system.com

. "$SHARED/rsyslog_omfwd.sh"
setup_rsyslog_omfwd_fixture tls || exit 1

# The existing TCP destination is supported; only obsolete parameter names need
# normalization. This must remain a real scan/remediate/rescan scenario.
cat >> "$RSYSLOG_CONF" <<'EOF'
action(type="omfwd" target="remote.system.com" protocol="tcp" port="6514" StreamDriver="ossl" tls="on" tls.authmode="x509/name" tls.permittedpeer="remote.system.com")
EOF
