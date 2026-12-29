# platform = multi_platform_all
# reboot = false
# strategy = restrict
# complexity = low
# disruption = low

{{{ bash_instantiate_variables("var_network_sniffer_disable_multicast") }}}

# Only interfaces that are in promiscuous mode are changed, as in the Ansible
# remediation. Multicast is also turned off on those interfaces only when
# var_network_sniffer_disable_multicast is set to disable.
while IFS= read -r line; do
    if [[ "$line" =~ ^[0-9]+:\ ([^:]+):\ \<([^>]*)\> ]]; then
        interface="${BASH_REMATCH[1]%%@*}"
        flags=",${BASH_REMATCH[2]},"
        if [[ "$flags" == *,PROMISC,* ]]; then
            if [ "$var_network_sniffer_disable_multicast" = "disable" ]; then
                ip link set dev "$interface" multicast off promisc off
            else
                ip link set dev "$interface" promisc off
            fi
        fi
    fi
done < <(ip -o link show)
