#!/bin/bash
# remediation = bash
# Ansible preserves a nonempty invalid assignment and requires manual migration.

USER="cac_user"
useradd -M $USER

sed -i "s/\($USER:x:[0-9]*:[0-9]*:.*:\).*\(:.*\)$/\1\/\2/g" /etc/passwd
