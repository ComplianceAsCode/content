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
if [ -f "$postfix_main_cf" ]; then
    postfix_tmp="$(mktemp)"
    RELAYHOST="$var_postfix_relayhost" awk '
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
    ' "$postfix_main_cf" > "$postfix_tmp"
    if ! cmp -s "$postfix_main_cf" "$postfix_tmp"; then
        cat "$postfix_tmp" > "$postfix_main_cf"
    fi
    rm -f "$postfix_tmp"
else
    printf 'relayhost = %s\n' "$var_postfix_relayhost" > "$postfix_main_cf"
fi
