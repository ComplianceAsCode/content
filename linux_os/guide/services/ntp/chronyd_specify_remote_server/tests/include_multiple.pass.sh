#!/bin/bash
# packages = chrony
# platform = multi_platform_fedora,multi_platform_ol,multi_platform_rhel,multi_platform_almalinux

include_dir="/etc/chrony.d"
mkdir -p "$include_dir"

cat > {{{ chrony_conf_path }}} << EOF
include $include_dir/rox-empty.conf
  INCLUDE $include_dir/rox-ntp
EOF
printf 'makestep 1 3\n' > "$include_dir/rox-empty.conf"
printf 'SERVER time.example.com iburst\n' > "$include_dir/rox-ntp"
