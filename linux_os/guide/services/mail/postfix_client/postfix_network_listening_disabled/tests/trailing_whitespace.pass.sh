#!/bin/bash
# packages = postfix

# Postfix ignores whitespace at the end of a line
printf 'inet_interfaces = loopback-only  \n' > /etc/postfix/main.cf
systemctl start postfix
systemctl enable postfix
