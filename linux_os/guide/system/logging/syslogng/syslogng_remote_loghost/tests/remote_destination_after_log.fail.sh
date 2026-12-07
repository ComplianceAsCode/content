#!/bin/bash
# platform = multi_platform_all
# packages = syslog-ng,linux-base
# remediation = none

mkdir -p /etc/syslog-ng/conf.d
cat > /etc/syslog-ng/conf.d/cac-test.conf <<'CONF'
# The log statement ends before the reference to the remote destination.
destination d_cac_remote { network("192.0.2.10"); };
log { source(s_src); };
destination d_cac_unused { channel { destination(d_cac_remote); }; };
CONF
