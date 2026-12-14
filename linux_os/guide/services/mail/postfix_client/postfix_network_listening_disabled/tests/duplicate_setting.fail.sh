#!/bin/bash
# packages = postfix

# Postfix uses the last setting
printf 'inet_interfaces = loopback-only\ninet_interfaces = all\n' > /etc/postfix/main.cf
systemctl enable postfix
systemctl start postfix
