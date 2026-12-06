#!/bin/bash
# packages = apparmor-utils
# platform = multi_platform_debian

# The apparmor package's unconfined placeholder profiles are disabled (not
# loaded) and every other profile is enforced.
apparmor_parser -q -r /etc/apparmor.d/
apparmor_placeholders=$(dpkg-query -L apparmor 2>/dev/null | grep -E '^/etc/apparmor\.d/[^/]+$' || true)
for profile in /etc/apparmor.d/*; do
    [ -f "$profile" ] || continue
    if printf '%s\n' "$apparmor_placeholders" | grep -qxF "$profile" \
        && grep -qE '^[[:space:]]*profile[[:space:]].*flags=\(unconfined\)' "$profile"; then
        mkdir -p /etc/apparmor.d/disable
        ln -sf "$profile" "/etc/apparmor.d/disable/$(basename "$profile")"
        apparmor_parser -R "$profile" >/dev/null 2>&1 || true
    else
        aa-enforce "$profile"
    fi
done
