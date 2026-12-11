# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

{{{ find_python() }}}

while IFS=: read -r _ _ uid _ _ home _; do
    if [[ $uid -ge {{{ uid_min }}} && $uid -ne {{{ nobody_uid }}} && \
          $home != / && -d $home ]]; then
        {{{ bash_file_descriptor_chown_operation(
            '"$home"', '"$uid"', '-1', 'directory', 'skip'
        ) }}}
    fi
done < /etc/passwd
