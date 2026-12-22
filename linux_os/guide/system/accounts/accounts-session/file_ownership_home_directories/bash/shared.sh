# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

while IFS=: read -r uid home; do
    {{{ file_owner_apply_owner_to_dir("$home", "$uid") }}}
done < <(awk -F: '{ if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}} && $6 != "/") print $3 ":" $6 }' /etc/passwd)
