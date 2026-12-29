# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low


{{{ bash_instantiate_variables("var_sudo_timestamp_timeout") }}}

{{% if product in [ 'sle16', 'slmicro6' ] %}}
{{{ bash_copy_distro_defaults("/usr/etc/sudoers", "/etc/sudoers") }}}
{{{ lineinfile_absent("/etc/sudoers", "^\s*@includedir\s*/usr/etc/sudoers\.d", sed_path_separator="#", rule_id=rule_id) }}}
{{% endif %}}

if grep -Px '^[\s]*Defaults.*timestamp_timeout[\s]*=.*' /etc/sudoers.d/*; then
    # On a well-formed Defaults list without quotes, backslashes or comments that names
    # timestamp_timeout once, remove only that item; delete any other line that sets it.
    find /etc/sudoers.d/ -type f -exec sed -Ei \
        -e '/^[[:blank:]]*Defaults[[:blank:]]+[^,=[:blank:]"\\#]+([[:blank:]]*=[[:blank:]]*[^,[:blank:]"\\#]+)?([[:blank:]]*,[[:blank:]]*[^,=[:blank:]"\\#]+([[:blank:]]*=[[:blank:]]*[^,[:blank:]"\\#]+)?)*[[:blank:]]*$/{/timestamp_timeout.*timestamp_timeout/!{
            s/[[:blank:]]*,[[:blank:]]*timestamp_timeout[[:blank:]]*=[[:blank:]]*[^,[:blank:]]+//
            s/^([[:blank:]]*Defaults[[:blank:]]+)timestamp_timeout[[:blank:]]*=[[:blank:]]*[^,[:blank:]]+[[:blank:]]*,[[:blank:]]*/\1/
        }}' \
        -e "/^[[:blank:]]*Defaults.*timestamp_timeout[[:blank:]]*=.*/d" {} \;
fi

if /usr/sbin/visudo -qcf /etc/sudoers; then
    cp /etc/sudoers /etc/sudoers.bak
    chmod 0440 /etc/sudoers.bak
    if ! grep -P '^[\s]*Defaults.*timestamp_timeout[\s]*=[\s]*[-]?\w+.*$' /etc/sudoers; then
        # sudoers file doesn't define Option timestamp_timeout
        echo "Defaults timestamp_timeout=${var_sudo_timestamp_timeout}" >> /etc/sudoers
    else
        # sudoers file defines Option timestamp_timeout, remediate wrong values if present
        if grep -qP "^[\s]*Defaults\s.*\btimestamp_timeout[\s]*=[\s]*(?!${var_sudo_timestamp_timeout}\b)[-]?\w+\b.*$" /etc/sudoers; then
            sed -Ei "s/(^[[:blank:]]*Defaults.*timestamp_timeout[[:blank:]]*=)[[:blank:]]*[-]?\w+(.*$)/\1${var_sudo_timestamp_timeout}\2/" /etc/sudoers
        fi
    fi

    # Check validity of sudoers and cleanup bak
    if /usr/sbin/visudo -qcf /etc/sudoers; then
        rm -f /etc/sudoers.bak
    else
        echo "Fail to validate remediated /etc/sudoers, reverting to original file."
        mv /etc/sudoers.bak /etc/sudoers
        false
    fi
else
    echo "Skipping remediation, /etc/sudoers failed to validate"
    false
fi
