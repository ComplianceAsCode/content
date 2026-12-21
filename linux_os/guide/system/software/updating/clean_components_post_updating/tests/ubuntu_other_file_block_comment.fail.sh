#!/bin/bash
# platform = multi_platform_ubuntu

file=/etc/apt/apt.conf.d/50unattended-upgrades
other_file=/etc/apt/apt.conf.d/99custom

mkdir -p /etc/apt/apt.conf.d
cat << 'EOF' > "$file"
// Unattended-Upgrade::Remove-Unused-Dependencies "true";
// Unattended-Upgrade::Remove-Unused-Kernel-Packages "true";
EOF

cat << 'EOF' > "$other_file"
/*
Unattended-Upgrade::Remove-Unused-Dependencies "false";
*/
/* APT::Periodic::Update-Package-Lists "1"; Unattended-Upgrade::Remove-Unused-Kernel-Packages "false"; */
Unattended-Upgrade::Remove-Unused-Dependencies "false";
EOF
