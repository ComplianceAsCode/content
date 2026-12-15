#!/bin/bash
# packages = postfix
# variables = var_postfix_relayhost=smtp.example.com

sed -i "/^#\?relayhost[[:space:]]*=/d" /etc/postfix/main.cf
sed -i "/^mydestination[[:space:]]*=/d;/^mynetworks[[:space:]]*=/d" /etc/postfix/main.cf
cat >> /etc/postfix/main.cf << 'EOF'
mydestination = localhost
relayhost =
    old-relay.example.com
# Networks allowed to relay
mynetworks = 127.0.0.0/8
    [::1]/128
EOF
