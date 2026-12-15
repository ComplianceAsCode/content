#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu

# The commented action has no StreamDriver, but rsyslog skips it
{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<EOF
/*
*.* action(type="omfwd" protocol="tcp" Target="old.system.com" port="6514")
*/
*.* action(type="omfwd" protocol="tcp" Target="remote.system.com" port="6514" StreamDriver="gtls" StreamDriverMode="1" StreamDriverAuthMode="x509/name")
EOF
