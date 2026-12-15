# platform = Ubuntu 24.04,Ubuntu 26.04

{{{ bash_instantiate_variables("var_accounts_passwords_pam_faillock_root_unlock_time") }}}

{{{ bash_enable_pam_faillock_directly_in_pam_files() }}}

# Let root inherit unlock_time when no separate timeout is configured.
faillock_conf="{{{ pam_faillock_conf_path }}}"
if [ ! -e "$faillock_conf" ] || ! grep -Eq '^[[:blank:]]*even_deny_root[[:blank:]]*(#.*)?$' "$faillock_conf"; then
    if [ -s "$faillock_conf" ] && [ -n "$(tail -c 1 "$faillock_conf")" ]; then
        echo >> "$faillock_conf"
    fi
    echo 'even_deny_root' >> "$faillock_conf"
fi

# Preserve longer timeouts and comments, including on repeated settings.
minimum="$var_accounts_passwords_pam_faillock_root_unlock_time"
while read -r value; do
    if [[ "$value" == never ]] || (( 10#$value < minimum )); then
        sed -Ei --follow-symlinks "s/^([[:blank:]]*root_unlock_time[[:blank:]]*=[[:blank:]]*)$value([[:blank:]]*(#.*)?)$/\1$minimum\2/" "$faillock_conf"
    fi
done < <(sed -nE 's/^[[:blank:]]*root_unlock_time[[:blank:]]*=[[:blank:]]*([0-9]+|never)[[:blank:]]*(#.*)?$/\1/p' "$faillock_conf")
