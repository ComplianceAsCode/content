# platform = multi_platform_ubuntu,multi_platform_debian

# ufw default stops with "Missing policy for 'forward'" when the line is missing
if ! grep -q '^DEFAULT_FORWARD_POLICY=' /etc/default/ufw; then
    {{{ bash_ensure_nl_at_eof('/etc/default/ufw') | indent(4) }}}
    echo 'DEFAULT_FORWARD_POLICY="DROP"' >> /etc/default/ufw
fi
ufw default deny routed
