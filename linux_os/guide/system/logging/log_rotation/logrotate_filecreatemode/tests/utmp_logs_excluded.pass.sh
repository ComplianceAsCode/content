#!/bin/bash
# packages = logrotate,linux-base

rm -f /etc/logrotate.d/*
cat > /etc/logrotate.conf << 'EOF'
weekly
rotate 4
create
include /etc/logrotate.d
EOF

cat > /etc/logrotate.d/wtmp << 'EOF'
# no packages own wtmp -- we'll rotate it here
/var/log/wtmp {
    missingok
    monthly
    create 0664 root utmp
    minsize 1M
    rotate 1
}
EOF
cat > /etc/logrotate.d/btmp << 'EOF'
/var/log/btmp
/var/log/lastlog
{
    missingok
    monthly
    create 0660 root utmp
    rotate 1
}
EOF
