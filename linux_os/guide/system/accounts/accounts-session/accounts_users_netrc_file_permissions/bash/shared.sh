# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

for user in $(awk -F':' '{ if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}}) print $1 }' /etc/passwd); do
    home_dir=$(getent passwd "$user" | cut -d: -f6)
    while IFS= read -r -d '' file; do
        {{{ file_permissions_apply_mode_to_file("$file", "0600") }}}
    done < <(find -P "${home_dir}/.netrc" -type f -print0)
done
