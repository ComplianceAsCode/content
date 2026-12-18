# platform = multi_platform_all

{{{ find_python() }}}

# shellcheck disable=SC2174
mkdir -p --mode 000 /tmp/tmp-inst
chmod 000 /tmp/tmp-inst
chcon --reference=/tmp /tmp/tmp-inst

{{{ bash_file_descriptor_write_operation(
    '/etc/security/namespace.conf', none,
    '/tmp     /tmp/tmp-inst/        level      root,adm',
    regex='^\\s*/tmp\\s+'
) }}}
