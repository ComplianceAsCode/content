#!/bin/bash
# packages = postfix

# Postfix reads the indented line as part of inet_interfaces, so the value isn't loopback-only.
# Postfix doesn't start with this value, so the service is only enabled.
printf 'inet_interfaces = loopback-only\n    127.0.0.1\n' > /etc/postfix/main.cf
systemctl enable postfix
