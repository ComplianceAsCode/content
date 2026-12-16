#!/bin/bash
# packages = postfix

# Without the setting, Postfix listens on all interfaces
printf 'smtpd_banner = $myhostname ESMTP\n' > /etc/postfix/main.cf
systemctl start postfix
systemctl enable postfix
