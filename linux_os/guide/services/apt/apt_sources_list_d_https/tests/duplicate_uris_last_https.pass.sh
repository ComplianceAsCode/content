#!/bin/bash
# platform = multi_platform_ubuntu

find /etc/apt/sources.list.d -maxdepth 1 -type f \( -name '*.list' -o -name '*.sources' \) -exec sed -ri 's#http://#https://#g' {} + 2>/dev/null || true
# APT uses the last URIs field
cat > /etc/apt/sources.list.d/cac-test.sources <<'EOF'
Types: deb
URIs: http://example.invalid/ignored
URIs: https://example.invalid/active
Suites: resolute
Components: main
EOF
