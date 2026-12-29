#!/bin/bash
# packages = usbguard
# remediation = bash

# Ansible requires the complete daemon configuration before editing it.
rm -f "/etc/usbguard/usbguard-daemon.conf"
