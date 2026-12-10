#!/bin/bash
# remediation = bash
# Ansible preserves a nonempty invalid assignment and requires manual migration.

USER="cac_user"
useradd -M $USER

sed -i 's/\(.*:x:[0-9]\{4,\}:[0-9]*:.*:\).*\(:.*\)$/\1\/tmp\2/g' /etc/passwd
