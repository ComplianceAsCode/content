#!/bin/bash

# Only cac_bad fails. cac_custom (valid custom home) and cac_svc (nologin
# service account) must keep their home directories after remediation.
useradd -M -d /srv/data/cac_custom cac_custom
useradd -M -d /var/lib/cac_svc -s /sbin/nologin cac_svc
useradd -M cac_bad

sed -i "s/^\(cac_bad:[^:]*:[^:]*:[^:]*:[^:]*:\)[^:]*:/\1:/" /etc/passwd
