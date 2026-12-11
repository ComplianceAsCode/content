#!/bin/bash
# packages = ufw
# remediation = none

# ufw default deny routed exits with "Missing policy for 'forward'"
# when /etc/default/ufw has no DEFAULT_FORWARD_POLICY line, so the
# remediation can't restore it.

sed -i '/^DEFAULT_FORWARD_POLICY=/d' /etc/default/ufw
