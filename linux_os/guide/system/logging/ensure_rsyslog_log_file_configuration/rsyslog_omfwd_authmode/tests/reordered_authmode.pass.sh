#!/bin/bash
# packages = rsyslog,rsyslog-openssl,python3
# variables = rsyslog_remote_loghost_address=remote.system.com

{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_CONF <<EOF
action(target="remote.system.com"
       StreamDriverPermittedPeers="remote.system.com"
       type="omfwd"
       protocol="tcp"
       port="6514"
       StreamDriver="ossl"
       StreamDriverMode="1"
       StreamDriverAuthMode="x509/name")
EOF
