#!/bin/bash
find /var/log -type f -exec chmod u-x,g-wx,o-rwx {} +
touch /var/log/dnf.log
chmod 0640 /var/log/dnf.log
