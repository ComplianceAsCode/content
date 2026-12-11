# platform = Red Hat Virtualization 4,multi_platform_rhel,multi_platform_ol,multi_platform_sle,multi_platform_slmicro,multi_platform_ubuntu,multi_platform_almalinux
{{{ find_python() }}}

DIRS=(/bin /usr/bin /usr/local/bin /sbin /usr/sbin /usr/local/sbin /usr/libexec)
for dir_path in "${DIRS[@]}"; do
    if [[ -d $dir_path ]]; then
        find -P "$dir_path" -type f -perm /022 \
            -exec {{{ bash_file_descriptor_chmod_operation(
                '{}', 'g-w,o-w', true, 'file', 'skip'
            ) }}} +
    fi
done
