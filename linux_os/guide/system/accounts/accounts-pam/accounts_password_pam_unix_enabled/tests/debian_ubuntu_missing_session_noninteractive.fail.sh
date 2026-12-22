#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu

# Replace the unix profile with one whose Session lines are interactive only,
# so common-session-noninteractive has no pam_unix.so line.
config_file=/usr/share/pam-configs/tmpunix

cat << EOF_PAM > "$config_file"
Name: Unix authentication for interactive sessions only
Default: yes
Priority: 256
Conflicts: unix
Auth-Type: Primary
Auth:
	[success=end default=ignore]	pam_unix.so nullok try_first_pass
Auth-Initial:
	[success=end default=ignore]	pam_unix.so nullok
Account-Type: Primary
Account:
	[success=end new_authtok_reqd=done default=ignore]	pam_unix.so
Account-Initial:
	[success=end new_authtok_reqd=done default=ignore]	pam_unix.so
Session-Type: Additional
Session-Interactive-Only: yes
Session:
	required	pam_unix.so
Session-Initial:
	required	pam_unix.so
Password-Type: Primary
Password:
	[success=end default=ignore]	pam_unix.so obscure use_authtok try_first_pass yescrypt
Password-Initial:
	[success=end default=ignore]	pam_unix.so obscure yescrypt
EOF_PAM

DEBIAN_FRONTEND=noninteractive pam-auth-update --enable tmpunix --disable unix
rm "$config_file"
