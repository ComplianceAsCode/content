# platform = multi_platform_all

{{{ find_python() }}}

# shellcheck disable=SC2174
mkdir -p --mode 000 /var/tmp/tmp-inst
chmod 000 /var/tmp/tmp-inst
chcon --reference=/var/tmp /var/tmp/tmp-inst

{{{ bash_file_descriptor_write_operation(
    '/etc/security/namespace.conf', none,
    '/var/tmp /var/tmp/tmp-inst/    level      root,adm',
    regex='^\\s*/var/tmp\\s+'
) }}}
