# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

for user in $(awk -F':' '{ if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}} && $6 != "/") print $1 }' /etc/passwd); do
    home_dir=$(getent passwd "$user" | cut -d: -f6)
    group=$(getent passwd "$user" | cut -d: -f4)
    # Only update the group-ownership when necessary. This will avoid changing the inode timestamp
    # when the group is already defined as expected, therefore not impacting in possible integrity
    # check systems that also check inodes timestamps.
    # Process children before changing directory groups to retain staging ancestors.
    while IFS= read -r -d '' home_path_type && \
        IFS= read -r -d '' home_path; do
        case "$home_path_type" in
            f)
                {{{ file_groupowner_apply_group_to_file("$home_path", "$group") }}}
                ;;
            d)
                {{{ file_groupowner_apply_group_to_dir("$home_path", "$group") }}}
                ;;
            *)
                chgrp -f --no-dereference -- "$group" "$home_path"
                ;;
        esac
    done < <(find -P "$home_dir" -depth -not -group "$group" -printf '%y\0%p\0')
done
