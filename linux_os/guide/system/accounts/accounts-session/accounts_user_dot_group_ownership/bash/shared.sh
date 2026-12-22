# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

while IFS=: read -r gid home; do
    while IFS= read -r -d '' file; do
        {{{ file_groupowner_apply_group_to_file("$file", "$gid") }}}
    done < <(find -P "$home" -maxdepth 1 -type f -name "\.[^.]*" -print0)
done < <(awk -F: '{if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}}) print $4":"$6}' /etc/passwd)
