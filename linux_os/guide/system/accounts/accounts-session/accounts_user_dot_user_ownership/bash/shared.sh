# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

while IFS=: read -r uid home; do
    while IFS= read -r -d '' file; do
        {{{ file_owner_apply_owner_to_file("$file", "$uid") }}}
    done < <(find -P "$home" -maxdepth 1 -type f -name "\.[^.]*" -print0)
done < <(awk -F: '{if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}}) print $3":"$6}' /etc/passwd)
