#!/bin/bash
# packages = postfix

# Postfix uses the last setting, which lists two addresses across two lines. The addresses may
# not exist where the scenario runs, so the service is only enabled.
printf 'inet_interfaces = loopback-only\ninet_interfaces = 127.0.0.1,\n    [::1]\n' > /etc/postfix/main.cf
systemctl enable postfix
