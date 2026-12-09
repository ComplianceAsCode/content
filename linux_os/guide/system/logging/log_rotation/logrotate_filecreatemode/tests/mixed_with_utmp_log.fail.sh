#!/bin/bash
# packages = logrotate,linux-base

rm -f /etc/logrotate.d/*
cat > /etc/logrotate.conf << 'EOF'
weekly
rotate 4
create
include /etc/logrotate.d
EOF

cat > /etc/logrotate.d/test << 'EOF'
/var/log/wtmp /var/log/test.log {
    monthly
    create 0664 root utmp
}
EOF
