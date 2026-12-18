#!/bin/bash
# packages = audit

echo "-a always,exit -F arch=b32 -S sethostname,setdomainname -F key=audit_rules_networkconfig_modification" >> /etc/audit/rules.d/networkconfig.rules
echo "-a always,exit -F arch=b64 -S sethostname,setdomainname -F key=audit_rules_networkconfig_modification" >> /etc/audit/rules.d/networkconfig.rules
echo "-w /etc/issue -p wa" >> /etc/audit/rules.d/networkconfig.rules
echo "-w /etc/issue.net -p wa" >> /etc/audit/rules.d/networkconfig.rules
echo "-w /etc/hosts -p wa" >> /etc/audit/rules.d/networkconfig.rules
{{% if 'ubuntu' in product -%}}
echo "-w /etc/networks -p wa" >> /etc/audit/rules.d/networkconfig.rules
echo "-w /etc/network/ -p wa" >> /etc/audit/rules.d/networkconfig.rules
{{% elif product in ['opensuse16', 'sle16', 'slmicro6'] %}}
echo "-w /etc/NetworkManager/system-connections -p wa " >> /etc/audit/rules.d/networkconfig.rules
{{% else -%}}
echo "-w /etc/sysconfig/network -p wa" >> /etc/audit/rules.d/networkconfig.rules
{{% endif %}}
{{% if product in ['ubuntu2404', 'ubuntu2604'] %}}
echo "-w /etc/netplan/ -p wa" >> /etc/audit/rules.d/networkconfig.rules
{{% endif %}}
