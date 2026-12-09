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
/var/log/test.log
/var/log/other.log
{
    rotate 4
    weekly
    create 0644 root adm
}
EOF
