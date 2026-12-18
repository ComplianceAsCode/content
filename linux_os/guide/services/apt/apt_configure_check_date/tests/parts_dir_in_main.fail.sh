#!/bin/bash
# platform = multi_platform_ubuntu

mkdir -p /etc/apt/apt.conf.d
touch /etc/apt/apt.conf
find /etc/apt/apt.conf /etc/apt/apt.conf.d -maxdepth 1 -type f -exec sed -ri '/^[[:space:]]*Acquire::Check-Date[[:space:]]+/Id' {} + 2>/dev/null || true

# APT reads the parts directory before the main file, so it never reads cac-unread.d
mkdir -p /etc/apt/cac-unread.d
echo 'Acquire::Check-Date "true";' > /etc/apt/cac-unread.d/99-cis-repository-security
echo 'Acquire::Check-Date "false";' >> /etc/apt/apt.conf.d/99-cis-repository-security
echo 'Dir::Etc::parts "cac-unread.d";' >> /etc/apt/apt.conf
