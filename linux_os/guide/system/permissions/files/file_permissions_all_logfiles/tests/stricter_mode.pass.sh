#!/bin/bash
find /var/log -type f -exec chmod 0600 {} +
touch /var/log/dnf.log
chmod 0600 /var/log/dnf.log
