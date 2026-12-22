# platform = multi_platform_ubuntu
# reboot = false
# strategy = restrict
# complexity = medium
# disruption = medium

while IFS=: read -r _ _ _ _ _ home shell; do
    grep -qxF "$shell" /etc/shells 2>/dev/null || continue
    [[ "$shell" == */nologin || "$shell" == */false || ! -d "$home" ]] && continue
    case $(findmnt -no FSTYPE --target "$home" 2>/dev/null) in
        nfs|nfs4|cifs|smbfs|smb3|fuse.sshfs|afs|ncpfs|glusterfs|ceph) continue ;;
    esac
    while IFS= read -r -d '' dot_dir; do
        if [[ ${dot_dir##*/} == .ssh ]]; then
            {{{ file_permissions_apply_mode_to_dir("$dot_dir", "go-rwx") }}}
        else
            {{{ file_permissions_apply_mode_to_dir("$dot_dir", "g-w,o-rwx") }}}
        fi
    done < <(find "$home" -xdev -mindepth 1 -type d -name '.*' -print0 2>/dev/null)
done < /etc/passwd
