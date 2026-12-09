# platform = multi_platform_all
# reboot = false
# strategy = configure
# complexity = low
# disruption = low

# Lower to 0640 the mode of the create directives that are global or that
# apply to log files under /var/log, except wtmp, btmp, lastlog and the files
# in /var/log/apt/. The owner and group of the directives are kept.
for lr_file in /etc/logrotate.conf /etc/logrotate.d/*; do
    [ -f "$lr_file" ] || continue
    lr_tmp="$(mktemp)"
    awk '
    function restrict(m,    n, p, u, g) {
        n = length(m)
        p = (n == 4) ? substr(m, 1, 1) : ""
        u = substr(m, n - 2, 1) + 0
        g = substr(m, n - 1, 1) + 0
        u = u - (u % 2)
        g = (g >= 4) ? 4 : 0
        return p u g "0"
    }
    function header_applies(h,    n, i, f, a) {
        n = split(h, a, /[ \t\n{]+/)
        for (i = 1; i <= n; i++) {
            f = a[i]
            gsub(/["\047]/, "", f)
            if (f !~ /^\/var\/log\//) continue
            if (f ~ /^\/var\/log\/apt\//) continue
            sub(/.*\//, "", f)
            if (f ~ /^([bw]tmp|lastlog)/) continue
            return 1
        }
        return 0
    }
    {
        line = $0
        if (line ~ /^[ \t]*#/) { print; next }
        if (!in_stanza) {
            if (index(line, "{")) {
                header = header " " substr(line, 1, index(line, "{") - 1)
                applies = header_applies(header)
                in_stanza = 1
                header = ""
                print
                next
            }
            if (match(line, /^[ \t]*create[ \t]+[0-7][0-7][0-7][0-7]?([ \t]|$)/)) {
                applies_here = 1
            } else {
                header = header " " line
                print
                next
            }
        } else {
            if (index(line, "}")) { in_stanza = 0; print; next }
            applies_here = applies
        }
        if (applies_here && match(line, /^[ \t]*create[ \t]+[0-7][0-7][0-7][0-7]?([ \t]|$)/)) {
            pre = line; sub(/create[ \t]+.*/, "", pre)
            rest = substr(line, length(pre) + 1)
            sep = rest; sub(/^create/, "", sep); m = sep; sub(/[0-7]+.*/, "", sep)
            sub(/^[ \t]+/, "", m); post = m; sub(/^[0-7]+/, "", post); sub(/[^0-7].*/, "", m)
            print pre "create" sep restrict(m) post
            next
        }
        print
    }
    ' "$lr_file" > "$lr_tmp"
    if ! cmp -s "$lr_file" "$lr_tmp"; then
        cat "$lr_tmp" > "$lr_file"
    fi
    rm -f "$lr_tmp"
done
