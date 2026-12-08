#!/bin/bash
# packages = postfix
# variables = var_postfix_relayhost=smtp.example.com

sed -i "/^#\?relayhost[[:space:]]*=/d" /etc/postfix/main.cf
# Postfix joins the lines: the value is "smtp.example.com other.example.com".
cat >> /etc/postfix/main.cf << 'EOF'
relayhost = smtp.example.com
    other.example.com
EOF
