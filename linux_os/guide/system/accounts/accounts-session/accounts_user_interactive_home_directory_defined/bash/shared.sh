# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

{{%- if product == "hummingbird" %}}
{{%- set ignored_users = "nobody|nfsnobody|65532" %}}
{{%- else %}}
{{%- set ignored_users = "nobody|nfsnobody" %}}
{{%- endif %}}

# Select the users the OVAL check reports: UID >= {{{ uid_min }}}, not an ignored
# account name, login shell not nologin/false, home not of the form /<dir>/<name>.
# If usermod refuses a user (for example one with running processes, or a
# duplicate or malformed entry), that user stays failing and the fix exits
# non-zero.
home_dir_failed=0
while IFS= read -r user; do
    usermod -d "/home/$user" -- "$user" || home_dir_failed=1
done < <(awk -F':' '
    $3 ~ /^[0-9]+$/ && $3 + 0 >= {{{ uid_min }}} &&
    $1 !~ /^({{{ ignored_users }}})$/ &&
    $7 !~ /^(\/usr)?(\/sbin\/nologin|\/bin\/false)$/ &&
    $6 !~ /^\/[^\/]*\/[^\/]+/ { print $1 }' /etc/passwd)
[ "$home_dir_failed" -eq 0 ]
