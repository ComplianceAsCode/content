#!/bin/bash
# wtmp, btmp, and lastlog are kept at the modes login accounting uses.
find /var/log -type f -exec chmod u-x,g-wx,o-rwx {} +
touch /var/log/wtmp /var/log/btmp /var/log/lastlog
chmod 0664 /var/log/wtmp /var/log/lastlog
chmod 0660 /var/log/btmp
