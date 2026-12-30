#!/bin/bash

# cac_locked has "*" in the password field of /etc/passwd and an empty home,
# so the rule fails. The remediation must fix it whatever that field holds.
useradd -M cac_locked
sed -i "s/^cac_locked:[^:]*:\([^:]*:[^:]*:[^:]*:\)[^:]*:/cac_locked:*:\1:/" /etc/passwd
