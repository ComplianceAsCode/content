#!/bin/bash
# packages = logrotate,linux-base

rm -f /etc/logrotate.d/*
cat > /etc/logrotate.conf << 'EOF'
weekly
rotate 4
create
include /etc/logrotate.d
EOF

cat > /etc/logrotate.d/dpkg << 'EOF'
/var/log/dpkg.log {
	monthly
	rotate 12
	compress
	delaycompress
	missingok
	notifempty
	create 640 root root
}
EOF
