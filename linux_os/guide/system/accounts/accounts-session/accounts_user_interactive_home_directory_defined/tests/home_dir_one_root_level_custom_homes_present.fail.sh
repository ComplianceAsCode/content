#!/bin/bash
# remediation = bash

# Bash only: under Ansible a nonempty invalid home needs manual migration.

# Only cac_bad fails, its home is a root-level directory. cac_custom (valid
# custom home) and cac_svc (nologin service account) must keep their homes.
useradd -M -d /srv/data/cac_custom cac_custom
useradd -M -d /var/lib/cac_svc -s /sbin/nologin cac_svc
useradd -M -d /srv cac_bad
