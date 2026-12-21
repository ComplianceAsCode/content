#!/bin/bash
# platform = multi_platform_ubuntu

file=/etc/apt/apt.conf.d/50unattended-upgrades

mkdir -p /etc/apt/apt.conf.d
cat << 'EOF' > "$file"
Unattended-Upgrade::Remove-Unused-Dependencies "false"; APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1"; Unattended-Upgrade::Remove-Unused-Kernel-Packages "false";
EOF
