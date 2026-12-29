#!/bin/bash
# packages = rsyslog,rsyslog-openssl,python3

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<EOF
action(type="omfwd"
       protocol="tcp"
       Target="remote.system.com"
       port="6514"
       StreamDriver="ossl"
       streamdrivermode="1"
       StreamDriverAuthMode="x509/name" StreamDriverPermittedPeers="remote.system.com")
EOF
