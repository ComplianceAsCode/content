# platform = multi_platform_rhel,multi_platform_fedora,multi_platform_ol,multi_platform_sle,multi_platform_ubuntu,multi_platform_almalinux,multi_platform_debian

{{{ bash_instantiate_variables("var_postfix_inet_interfaces") }}}

if [ -f /etc/postfix/main.cf ]; then
    # postconf replaces the whole setting, including its continuation lines
    postconf -e "inet_interfaces = $var_postfix_inet_interfaces"
    # postfix status checks the master process, which Ubuntu 24.04 runs as postfix@-.service
    # while postfix.service only shows active (exited)
    if postfix status > /dev/null 2>&1; then
        systemctl restart postfix
    fi
fi
