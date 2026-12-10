#!/bin/bash

# Fixture setup for disposable Automatus targets. No production trust is reused.
setup_rsyslog_omfwd_fixture() {
    local transport="${1:-plain}"
    local key_file
    RSYSLOG_CONF=/etc/rsyslog.conf
    RSYSLOG_D_FOLDER=/etc/rsyslog.d
    RSYSLOG_D_CONF=/etc/rsyslog.d/encrypt.conf

    mkdir -p "$RSYSLOG_D_FOLDER" /var/lib/rsyslog || return 1
    # Isolate the scenario from package defaults and previous forwarding entries.
    rm -f -- "$RSYSLOG_D_FOLDER"/*.conf || return 1
    cat > "$RSYSLOG_CONF" <<'EOF' || return 1
module(load="imuxsock")
global(workDirectory="/var/lib/rsyslog")
*.* action(type="omfile" file="/var/log/rsyslog-omfwd-test.log")
include(file="/etc/rsyslog.d/*.conf" mode="optional")
EOF
    if [ "$transport" = tls ]; then
        mkdir -p /etc/pki/tls/certs || return 1
        key_file=$(mktemp) || return 1
        if ! openssl req -x509 -newkey rsa:2048 -nodes -days 1 \
            -subj '/CN=Rsyslog scenario test CA' \
            -addext 'basicConstraints=critical,CA:TRUE' \
            -addext 'keyUsage=critical,keyCertSign,cRLSign' \
            -keyout "$key_file" \
            -out /etc/pki/tls/certs/rsyslog-omfwd-test-ca.pem >/dev/null 2>&1; then
            rm -f -- "$key_file"
            return 1
        fi
        rm -f -- "$key_file" || return 1
        chmod 0644 /etc/pki/tls/certs/rsyslog-omfwd-test-ca.pem || return 1
        echo 'global(DefaultNetstreamDriverCAFile="/etc/pki/tls/certs/rsyslog-omfwd-test-ca.pem")' >> "$RSYSLOG_CONF"
    fi
}
