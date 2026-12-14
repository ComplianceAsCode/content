#!/bin/bash
# packages = postfix

# The second address continues the setting, so the fix must replace both lines
printf 'inet_interfaces = 127.0.0.1,\n    localhost\n' > /etc/postfix/main.cf
systemctl enable postfix
systemctl start postfix
