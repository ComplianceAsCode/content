#!/bin/bash
# platform = multi_platform_ubuntu

find /etc/apt/sources.list.d -maxdepth 1 -type f \( -name '*.list' -o -name '*.sources' \) -exec sed -ri 's#http://#https://#g' {} + 2>/dev/null || true
# APT uses the last URIs field
cat > /etc/apt/sources.list.d/cac-test.sources <<'EOF'
Types: deb
URIs: https://example.invalid/ignored
URIs: http://example.invalid/active
 http://example.invalid/also-active
Suites: resolute
Components: main
EOF
