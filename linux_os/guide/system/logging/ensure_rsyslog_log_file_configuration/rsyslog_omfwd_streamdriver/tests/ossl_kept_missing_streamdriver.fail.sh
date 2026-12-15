#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu

# The fix adds gtls to the second action and leaves ossl on the others, whatever the key's case
{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<EOF
action(type="omfwd" protocol="tcp" Target="remote1.system.com" port="6514" StreamDriver="ossl" StreamDriverMode="1" StreamDriverAuthMode="anon")
action(type="omfwd" protocol="tcp" Target="remote2.system.com" port="6514" StreamDriverMode="1" StreamDriverAuthMode="anon")
action(type="omfwd" protocol="tcp" Target="remote3.system.com" port="6514" STREAMDRIVER="ossl" StreamDriverMode="1" StreamDriverAuthMode="anon")
EOF
