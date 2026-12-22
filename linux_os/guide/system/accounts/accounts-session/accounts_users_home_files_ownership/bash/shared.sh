# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

for user in $(awk -F':' '{ if ($3 >= {{{ uid_min }}} && $3 != {{{ nobody_uid }}} && $6 != "/") print $1 }' /etc/passwd); do
    home_dir=$(getent passwd "$user" | cut -d: -f6)
    # Only update the ownership when necessary. This will avoid changing the inode timestamp
    # when the owner is already defined as expected, therefore not impacting in possible integrity
    # check systems that also check inodes timestamps.
    # Process children before changing directory ownership to retain staging ancestors.
    while IFS= read -r -d '' home_path_type && \
        IFS= read -r -d '' home_path; do
        case "$home_path_type" in
            f)
                {{{ file_owner_apply_owner_to_file("$home_path", "$user") }}}
                ;;
            d)
                {{{ file_owner_apply_owner_to_dir("$home_path", "$user") }}}
                ;;
            *)
                # Symlinks and special files have no corresponding pinning macro.
                chown -f --no-dereference -- "$user" "$home_path"
                ;;
        esac
    done < <(find -P "$home_dir" -depth -not -user "$user" -printf '%y\0%p\0')
done
