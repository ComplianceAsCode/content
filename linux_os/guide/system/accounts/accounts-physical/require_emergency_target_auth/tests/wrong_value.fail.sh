#!/bin/bash
# platform = multi_platform_almalinux,multi_platform_fedora,multi_platform_ol,multi_platform_rhel,multi_platform_sle,multi_platform_slmicro

if [ -f /etc/systemd/system/emergency.service.d/10-oscap.conf ]; then
    rm /etc/systemd/system/emergency.service.d/10-oscap.conf
fi
service_file="/usr/lib/systemd/system/emergency.service"
sulogin="/bin/bash"
if grep "^ExecStart=.*" "$service_file" ; then
    sed -i "s%^ExecStart=.*%ExecStart=-$sulogin emergency%" "$service_file"
else
    echo "ExecStart=-$sulogin emergency" >> "$service_file"
fi
