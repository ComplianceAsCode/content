#!/bin/bash
# packages = rsyslog
# platform = multi_platform_ubuntu
# remediation = none

# rsyslog skips actions inside /* */ comments, so this system forwards nothing
{{{ setup_rsyslog_remote_tls() }}}

cat >> $RSYSLOG_D_CONF <<EOF
/*
*.* action(type="omfwd" protocol="tcp" Target="remote1.system.com" port="6514" StreamDriver="gtls" StreamDriverMode="1" StreamDriverAuthMode="x509/name")
*/
/* *.* action(type="omfwd" protocol="tcp" Target="remote2.system.com" port="6514" StreamDriver="gtls" StreamDriverMode="1" StreamDriverAuthMode="x509/name") */
EOF
