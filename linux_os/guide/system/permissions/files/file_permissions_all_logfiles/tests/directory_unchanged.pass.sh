#!/bin/bash
# The directory itself is out of scope. Only regular files are checked.
chmod 0755 /var/log
find /var/log -type f -exec chmod u-x,g-wx,o-rwx {} +
touch /var/log/dnf.log
chmod 0640 /var/log/dnf.log
