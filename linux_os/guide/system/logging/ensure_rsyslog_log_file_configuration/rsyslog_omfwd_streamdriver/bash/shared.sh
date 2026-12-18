# platform = multi_platform_rhel,multi_platform_ubuntu
# reboot = false
# strategy = configure
# complexity = low
# disruption = low
{{%- if 'ubuntu' in product %}}
{{%- set stream_driver = "gtls" %}}
{{#- An omfwd action on a line that isn't a comment, after an optional selector such as *.* #}}
{{%- set omfwd_action = '((^|\\n)[^#\\n]*\\baction\\s*\\(\\s*type\\s*=\\s*"omfwd")' %}}

# The action may have a line break before type, so search each file as a whole
readarray -t files_containing_omfwd < <(grep -lzP '(?m)^[^#\n]*\baction\s*\(\s*(?i:type)\s*=\s*"omfwd"' /etc/rsyslog.conf /etc/rsyslog.d/*.conf 2>/dev/null)
if [ ${#files_containing_omfwd[@]} -gt 0 ]; then
    for file in "${files_containing_omfwd[@]}"; do
        # Edit the whole file at once. \x01 marks ossl drivers, which the check accepts with
        # the key in any case and the value in lowercase only, and then the actions that have a
        # driver, so only a missing or invalid driver becomes gtls.
        sed -i -E -e 'H;$!d;x;s/^\n//' \
            -e 's/(\b[Ss][Tt][Rr][Ee][Aa][Mm][Dd][Rr][Ii][Vv][Ee][Rr]\s*=\s*")(ossl")/\1\x01\2/g' \
            -e 's/({{{ omfwd_action }}}[^)]*\bstreamdriver\s*=\s*")[^"\x01]*"/\1{{{ stream_driver }}}"/gI' \
            -e 's/{{{ omfwd_action }}}([^)]*\bstreamdriver\s*=)/\1\x01\3/gI' \
            -e 's/{{{ omfwd_action }}}([^\x01])/\1 StreamDriver="{{{ stream_driver }}}"\3/gI' \
            -e 's/\x01//g' \
            "$file"
    done
fi
{{%- else %}}
{{%- set stream_driver = "ossl" %}}

{{% if product == "rhel10" %}}
{{{ bash_rsyslog_omfwd("driver") }}}
{{% else -%}}
readarray -t files_containing_omfwd < <(grep -rlE '^\s*action\s*\(\s*type\s*=\s*"omfwd"' /etc/rsyslog.conf /etc/rsyslog.d/*.conf 2>/dev/null)
if [ ${#files_containing_omfwd[@]} -gt 0 ]; then
    for file in "${files_containing_omfwd[@]}"; do
        sed -i -E -e 'H;$!d;x;s/^\n//' \
            -e 's|(\s*action\s*\(\s*type\s*=\s*["]omfwd["].*?)streamdriver\s*=\s*["][^"]*["](.*\))|\1streamdriver="{{{ stream_driver }}}"\2|gI' \
            "$file"
        if ! grep -qPzi '(?s)\s*action\s*\(\s*type\s*=\s*["]omfwd["].*?streamdriver\s*=.*?\).*' "$file"; then
            sed -i -E -e 'H;$!d;x;s/^\n//' \
                -e 's|(\s*action\s*\(\s*type\s*=\s*["]omfwd["])|\1\nstreamdriver="{{{ stream_driver }}}"|gI' \
                "$file"
        fi
    done
fi
{{%- endif %}}
{{%- endif %}}
