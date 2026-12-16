# platform = Red Hat Virtualization 4,multi_platform_fedora,multi_platform_ol,multi_platform_rhel,multi_platform_sle,multi_platform_slmicro,multi_platform_ubuntu,multi_platform_almalinux,multi_platform_debian

{{{ bash_instantiate_variables("var_auditd_space_left_action") }}}

var_auditd_space_left_action="$(echo $var_auditd_space_left_action | cut -d \| -f 1)"
#
# If space_left_action present in /etc/audit/auditd.conf, change value
# to var_auditd_space_left_action, else
# add "space_left_action = $var_auditd_space_left_action" to /etc/audit/auditd.conf
#

AUDITCONFIG=/etc/audit/auditd.conf

# auditd allows leading spaces but the macro only matches the key at the start of a line, so
# remove them first. The macro then replaces every space_left_action line.
if [ -f "$AUDITCONFIG" ]; then
    sed -i --follow-symlinks -E 's/^[[:blank:]]+(space_left_action\b)/\1/I' "$AUDITCONFIG"
fi

{{{ bash_replace_or_append("$AUDITCONFIG", '^space_left_action', "$var_auditd_space_left_action", cce_identifiers=cce_identifiers) }}}
