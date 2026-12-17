#!/bin/bash

# platform = multi_platform_ubuntu,multi_platform_debian
# remediation = none
# Writes a grub.cfg whose kernel line carries apparmor=1 but not
# security=apparmor, so only one of the rule's two criteria is satisfied.
file="/boot/grub/grub.cfg"
mkdir -p "$(dirname "$file")"
cat > "$file" <<'EOF'
menuentry 'Ubuntu' {
        linux   /boot/vmlinuz root=/dev/sda1 ro quiet splash apparmor=1
        initrd  /boot/initrd.img
}
EOF
