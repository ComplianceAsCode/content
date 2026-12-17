#!/bin/bash
# packages = apparmor-utils

# Load shipped profiles and put them in a compliant state first,
# so the failure comes only from the profile added below.
apparmor_parser -q -r /etc/apparmor.d/
aa-enforce /etc/apparmor.d/* 2>/dev/null

# A profile in kill mode is neither enforce nor complain, so the count
# of all profiles no longer equals enforce + complain.
cat <<'EOF' > /etc/apparmor.d/cac_kill_mode_profile
include <tunables/global>

profile cac_kill_mode_profile /usr/bin/cac_test_binary flags=(kill) {
  include <abstractions/base>
}
EOF

apparmor_parser -q -r /etc/apparmor.d/cac_kill_mode_profile
