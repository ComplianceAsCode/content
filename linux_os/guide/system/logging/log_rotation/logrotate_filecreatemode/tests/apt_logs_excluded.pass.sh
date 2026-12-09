#!/bin/bash
# packages = logrotate,linux-base

rm -f /etc/logrotate.d/*
cat > /etc/logrotate.conf << 'EOF'
weekly
rotate 4
create
include /etc/logrotate.d
EOF

cat > /etc/logrotate.d/apt << 'EOF'
/var/log/apt/term.log /var/log/apt/history.log {
    rotate 12
    monthly
    create 0644 root root
}
EOF
