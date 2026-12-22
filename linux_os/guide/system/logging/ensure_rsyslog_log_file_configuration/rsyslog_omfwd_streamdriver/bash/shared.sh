# platform = multi_platform_rhel,multi_platform_ubuntu
# reboot = false
# strategy = configure
# complexity = low
# disruption = low
{{%- if 'ubuntu' in product %}}
# Read each file as rsyslog does: double-quoted strings with backslash escapes, # comments to the
# end of the line and /* */ comments. In each action(...) with type="omfwd" among its parameters,
# a StreamDriver outside strings and comments whose value isn't gtls or ossl becomes gtls, and an
# action without one gets StreamDriver="gtls" after "(". Everything else is copied unchanged.
# The new content goes to a temporary file beside the real one, which replaces it only when it
# differs and in one step, so a failure at any point leaves the original as it was. The temporary
# name doesn't end in .conf, so rsyslog never reads it. A failure makes the fix exit nonzero.
omfwd_streamdriver_failed=""
for file in /etc/rsyslog.conf /etc/rsyslog.d/*.conf; do
    [ -f "$file" ] || continue
    target=$(readlink -f "$file")
    if ! tmp=$(mktemp "$target.XXXXXX"); then
        echo "Can't create a temporary file beside $target, so it's unchanged" >&2
        omfwd_streamdriver_failed=1
        continue
    fi
    if awk '
    function skip_string(p,   q, c) {
        for (q = p + 1; q <= n; q++) {
            c = substr(text, q, 1)
            if (c == "\\") q++
            else if (c == "\"") return q + 1
        }
        return n + 1
    }
    function skip_comment(p,   r) {
        if (substr(text, p, 1) == "#") {
            r = index(substr(text, p), "\n")
            return r ? p + r - 1 : n + 1
        }
        r = index(substr(text, p + 2), "*/")
        return r ? p + r + 3 : n + 1
    }
    function is_comment(p) {
        return substr(text, p, 1) == "#" || substr(text, p, 2) == "/*"
    }
    function blank(c) { return c == " " || c == "\t" || c == "\r" || c == "\n" }
    # p is the ( of an action. Returns the position after its ), and adds the change to out.
    function do_action(p,   k, c, s, key, m, vs, ve, val, is_omfwd, has_driver, dvs, dve, dval) {
        k = p + 1
        while (k <= n) {
            c = substr(text, k, 1)
            if (c == "\"") { k = skip_string(k); continue }
            if (is_comment(k)) { k = skip_comment(k); continue }
            if (c == ")") break
            # A key starts the list or follows whitespace or a /* */ comment, as in the check
            if (c ~ /[A-Za-z_]/ && (k == p + 1 || blank(substr(text, k - 1, 1)) || substr(text, k - 2, 2) == "*/")) {
                for (s = k; k <= n && substr(text, k, 1) ~ /[A-Za-z0-9_.]/; k++) ;
                key = tolower(substr(text, s, k - s))
                for (m = k; m <= n && blank(substr(text, m, 1)); m++) ;
                if (substr(text, m, 1) != "=") continue
                for (m++; m <= n && blank(substr(text, m, 1)); m++) ;
                if (substr(text, m, 1) != "\"") continue
                vs = m + 1; ve = skip_string(m) - 1; val = substr(text, vs, ve - vs)
                if (key == "type" && val == "omfwd") is_omfwd = 1
                if (key == "streamdriver") { has_driver = 1; dvs = vs; dve = ve; dval = val }
                k = ve + 1
                continue
            }
            k++
        }
        if (k > n) return n + 1
        if (is_omfwd && !has_driver) {
            out = out substr(text, last, p - last + 1) "StreamDriver=\"gtls\" "
            last = p + 1
        } else if (is_omfwd && dval != "gtls" && dval != "ossl") {
            out = out substr(text, last, dvs - last) "gtls"
            last = dve
        }
        return k + 1
    }
    BEGIN { RS = "\001" }
    { text = text $0 }
    END {
        n = length(text); last = 1; i = 1
        while (i <= n) {
            c = substr(text, i, 1)
            # A legacy $ directive takes the rest of its line, such as the /* of an include glob
            if (i == 1 || substr(text, i - 1, 1) == "\n") {
                for (j = i; j <= n && (substr(text, j, 1) == " " || substr(text, j, 1) == "\t"); j++) ;
                if (substr(text, j, 1) == "$") {
                    r = index(substr(text, j), "\n")
                    i = r ? j + r : n + 1
                    continue
                }
            }
            if (c == "\"") { i = skip_string(i); continue }
            if (is_comment(i)) { i = skip_comment(i); continue }
            if (substr(text, i, 6) == "action" && (i == 1 || substr(text, i - 1, 1) !~ /[A-Za-z0-9_]/)) {
                for (j = i + 6; j <= n && blank(substr(text, j, 1)); j++) ;
                if (substr(text, j, 1) == "(") { i = do_action(j); continue }
            }
            i++
        }
        printf "%s", out substr(text, last)
    }' "$target" > "$tmp" && { [ -s "$tmp" ] || [ ! -s "$target" ]; }; then
        if cmp -s "$tmp" "$target"; then
            rm -f "$tmp"
        elif ! { cp --attributes-only --preserve=mode,ownership,xattr -- "$target" "$tmp" && mv -f "$tmp" "$target"; }; then
            echo "Can't replace $target, so it's unchanged" >&2
            rm -f "$tmp"
            omfwd_streamdriver_failed=1
        fi
    else
        echo "Can't write the new content of $target, so it's unchanged" >&2
        rm -f "$tmp"
        omfwd_streamdriver_failed=1
    fi
done
[ -z "$omfwd_streamdriver_failed" ]
{{%- else %}}
{{%- set stream_driver = "ossl" %}}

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
