#!/bin/bash
# platform = multi_platform_all
# packages = syslog-ng,linux-base

mkdir -p /etc/syslog-ng/conf.d
cat > /etc/syslog-ng/conf.d/cac-test.conf <<'CONF'
# The remote destination is used in an embedded log path.
destination d_cac_remote { network("192.0.2.10"); };
log {
    source(s_src);
    filter { level(info..emerg); };
    log { destination(d_cac_remote); };
};
CONF
