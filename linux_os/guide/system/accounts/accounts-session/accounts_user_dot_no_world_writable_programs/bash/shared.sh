# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

mapfile -t interactive_home_dirs < <(awk -F':' '{ if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}}) print $6 }' /etc/passwd)

while IFS= read -r -d '' world_writable; do
    for homedir in "${interactive_home_dirs[@]}"; do
        if grep -q -d skip "$world_writable" "$homedir"/.*; then
            {{{ file_permissions_apply_mode_to_file("$world_writable", "o-w") }}}
            break
        fi
    done
done < <(find / -xdev -type f -perm -0002 -print0 2> /dev/null)
