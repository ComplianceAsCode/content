#!/bin/bash
# packages = rsyslog{{% if product == "rhel10" %}},rsyslog-gnutls,rsyslog-openssl,python3{{% endif %}}

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<EOF
action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" StreamDriverMode="1" StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
EOF
