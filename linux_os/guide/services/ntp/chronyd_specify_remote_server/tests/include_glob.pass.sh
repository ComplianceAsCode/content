#!/bin/bash
# packages = chrony
# platform = multi_platform_fedora,multi_platform_ol,multi_platform_rhel,multi_platform_almalinux

include_dir="/etc/chrony.d"
mkdir -p "$include_dir"

printf 'include %s/rox-*.conf\n' "$include_dir" > {{{ chrony_conf_path }}}
printf 'pool time.example.com iburst\n' > "$include_dir/rox-ntp.conf"
