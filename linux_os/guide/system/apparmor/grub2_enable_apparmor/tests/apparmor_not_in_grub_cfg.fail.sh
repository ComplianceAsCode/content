#!/bin/bash

# platform = multi_platform_ubuntu,multi_platform_debian
# remediation = none
# Writes a grub.cfg whose kernel line carries neither apparmor=1 nor
# security=apparmor. Check-only: the remediation regenerates grub.cfg with
# update-grub, which is not available in a container.
file="/boot/grub/grub.cfg"
mkdir -p "$(dirname "$file")"
cat > "$file" <<'EOF'
menuentry 'Ubuntu' {
	linux	/boot/vmlinuz root=/dev/sda1 ro quiet splash
	initrd	/boot/initrd.img
}
EOF
