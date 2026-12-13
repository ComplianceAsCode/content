# platform = multi_platform_rhel,multi_platform_ubuntu
# reboot = false
# strategy = configure
# complexity = low
# disruption = low
{{%- if 'ubuntu' in product %}}
{{%- set stream_driver = "gtls" %}}

# The action may have a line break before type, so search each file as a whole
readarray -t files_containing_omfwd < <(grep -lzP '(?m)^\s*action\s*\(\s*(?i:type)\s*=\s*"omfwd"' /etc/rsyslog.conf /etc/rsyslog.d/*.conf 2>/dev/null)
{{%- else %}}
{{%- set stream_driver = "ossl" %}}

readarray -t files_containing_omfwd < <(grep -rlE '^\s*action\s*\(\s*type\s*=\s*"omfwd"' /etc/rsyslog.conf /etc/rsyslog.d/*.conf 2>/dev/null)
{{%- endif %}}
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
