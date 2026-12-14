#!/bin/bash
# platform = multi_platform_ubuntu

mkdir -p /etc/apt/apt.conf.d
touch /etc/apt/apt.conf
find /etc/apt/apt.conf /etc/apt/apt.conf.d -maxdepth 1 -type f -exec sed -ri '/^[[:space:]]*Acquire::Check-Date[[:space:]]+/Id' {} + 2>/dev/null || true

# APT reads a number with a 0x prefix, so this enables date checking
echo 'Acquire::Check-Date "0x1";' >> /etc/apt/apt.conf.d/99-cis-repository-security
