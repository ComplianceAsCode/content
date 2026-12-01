#!/bin/bash
# platform = multi_platform_all
# packages = syslog-ng,linux-base

mkdir -p /etc/syslog-ng/conf.d
cat > /etc/syslog-ng/conf.d/cac-test.conf <<'CONF'
destination d_cac_remote {
    network(
        # Central log server
        "192.0.2.10"
    );
};
log { source(s_src); destination(d_cac_remote); };
CONF
