#!/bin/bash
# packages = logrotate,linux-base

rm -f /etc/logrotate.d/*
cat > /etc/logrotate.conf << 'EOF'
weekly
rotate 4
create
include /etc/logrotate.d
EOF

for name in dpkg alternatives; do
    cat > "/etc/logrotate.d/$name" << EOF
/var/log/$name.log {
	monthly
	rotate 12
	compress
	delaycompress
	missingok
	notifempty
	create 644 root root
}
EOF
done
