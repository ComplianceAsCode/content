# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

{{{ bash_instantiate_variables("var_postfix_relayhost") }}}

# Replace every relayhost setting, including its continuation lines, with a
# single line. Comment lines and empty lines followed by more continuation
# lines are part of the setting and are removed too; the ones after the last
# continuation line are kept. If relayhost is not set, add it.
postfix_main_cf=/etc/postfix/main.cf
postfix_rc=0
if [ -f "$postfix_main_cf" ]; then
    # Edit the file that a symbolic link points to, so the link is kept, and
    # write the new content next to it, so it can replace the file in one step.
    postfix_tmp=
    if ! postfix_real_cf="$(readlink -f "$postfix_main_cf")" ||
        ! postfix_tmp="$(mktemp "$postfix_real_cf.XXXXXX")"; then
        echo "Cannot create a temporary file for $postfix_main_cf" >&2
        postfix_rc=1
    elif ! RELAYHOST="$var_postfix_relayhost" awk '
        function flush() { printf "%s", pending; pending = "" }
        in_setting && /^[ \t]*(#.*)?$/ { pending = pending $0 "\n"; next }
        in_setting && /^[ \t]/ { pending = ""; next }
        { flush(); in_setting = 0 }
        /^relayhost[ \t]*=/ {
            print "relayhost = " ENVIRON["RELAYHOST"]
            in_setting = 1
            found = 1
            next
        }
        { print }
        END {
            flush()
            if (!found) print "relayhost = " ENVIRON["RELAYHOST"]
        }
        ' "$postfix_real_cf" > "$postfix_tmp"; then
        echo "Cannot generate the new content of $postfix_main_cf" >&2
        postfix_rc=1
    else
        postfix_cmp_rc=0
        cmp -s "$postfix_real_cf" "$postfix_tmp" || postfix_cmp_rc=$?
        case "$postfix_cmp_rc" in
            0) ;;
            1)
                # Give the new file the owner, group, mode and SELinux context
                # of the current one, then rename it over the current one.
                if ! chown --reference="$postfix_real_cf" "$postfix_tmp" ||
                    ! chmod --reference="$postfix_real_cf" "$postfix_tmp" ||
                    { command -v selinuxenabled > /dev/null && selinuxenabled &&
                        ! chcon --reference="$postfix_real_cf" "$postfix_tmp"; } ||
                    ! mv -f "$postfix_tmp" "$postfix_real_cf"; then
                    echo "Cannot replace $postfix_main_cf" >&2
                    postfix_rc=1
                fi
                ;;
            *)
                echo "Cannot compare $postfix_main_cf with its new content" >&2
                postfix_rc=1
                ;;
        esac
    fi
    if [ -n "$postfix_tmp" ]; then
        rm -f "$postfix_tmp"
    fi
elif ! printf 'relayhost = %s\n' "$var_postfix_relayhost" > "$postfix_main_cf"; then
    echo "Cannot write $postfix_main_cf" >&2
    postfix_rc=1
fi
[ "$postfix_rc" -eq 0 ]
