#!/bin/bash
# packages = ufw

sed -i '/^DEFAULT_FORWARD_POLICY=/d' /etc/default/ufw
