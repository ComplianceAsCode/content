#!/bin/bash
# platform = multi_platform_all
# packages = syslog-ng,linux-base
# remediation = none

mkdir -p /etc/syslog-ng/conf.d
cat > /etc/syslog-ng/conf.d/cac-test.conf <<'CONF'
# The remote destination is only referenced from another destination,
# and no log statement uses either of them.
destination d_cac_remote { network("192.0.2.10"); };
destination d_cac_unused { channel { destination(d_cac_remote); }; };
CONF
