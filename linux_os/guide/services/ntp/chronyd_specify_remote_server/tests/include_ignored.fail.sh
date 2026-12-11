#!/bin/bash
# packages = chrony
# platform = multi_platform_fedora,multi_platform_ol,multi_platform_rhel,multi_platform_almalinux

include_dir="/etc/chrony.d"
mkdir -p "$include_dir"

cat > {{{ chrony_conf_path }}} << EOF
include $include_dir/rox-active-*.conf
# include $include_dir/rox-commented.conf
EOF
printf '# server time.example.com iburst\n' > "$include_dir/rox-active-ntp.conf"
printf 'pool time.example.com iburst\n' > "$include_dir/rox-commented.conf"
printf 'server time.example.com iburst\n' > "$include_dir/rox-active-ntp.conf.bak"
