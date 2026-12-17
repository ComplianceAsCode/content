#!/bin/bash
find /var/log -type f -exec chmod u-x,g-wx,o-rwx {} +
touch /var/log/dnf.log
chmod 0644 /var/log/dnf.log
mkdir -p /var/log/testme
touch /var/log/testme/app.log
chmod 0644 /var/log/testme/app.log
