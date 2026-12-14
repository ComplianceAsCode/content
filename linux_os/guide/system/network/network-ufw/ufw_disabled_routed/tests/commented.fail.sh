#!/bin/bash
# packages = ufw

sed -i 's/^DEFAULT_FORWARD_POLICY=/#&/' /etc/default/ufw
