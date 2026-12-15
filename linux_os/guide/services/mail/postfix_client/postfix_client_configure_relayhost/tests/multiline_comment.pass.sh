#!/bin/bash
# packages = postfix
# variables = var_postfix_relayhost=smtp.example.com

sed -i "/^#\?relayhost[[:space:]]*=/d" /etc/postfix/main.cf
cat >> /etc/postfix/main.cf << 'EOF'
relayhost =
	# Relay server
	smtp.example.com
EOF
