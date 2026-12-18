#!/bin/bash
# packages = postfix

# Postfix reads an indented line as part of the previous setting, so inet_interfaces isn't set
printf 'smtpd_banner = $myhostname ESMTP\n  inet_interfaces = loopback-only\n' > /etc/postfix/main.cf
systemctl start postfix
systemctl enable postfix
