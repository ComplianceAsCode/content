#!/bin/bash
# packages = postfix
# variables = var_postfix_relayhost=smtp.example.com

sed -i "/^#\?relayhost[[:space:]]*=/d" /etc/postfix/main.cf
echo "relayhost =" >> /etc/postfix/main.cf
