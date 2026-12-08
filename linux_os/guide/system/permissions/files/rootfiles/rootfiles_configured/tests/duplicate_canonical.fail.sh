#!/bin/bash

cat > /etc/tmpfiles.d/rootfiles.conf << EOF
# Local configuration must be preserved when rootfiles entries are deduplicated.
d /var/tmp/example 0700 root root -
C /root/.bash_logout 644 root root - /usr/share/rootfiles/.bash_logout
C /root/.bash_logout 600 root root - /usr/share/rootfiles/.bash_logout
C /root/.bash_profile 644 root root - /usr/share/rootfiles/.bash_profile
C /root/.bash_profile 600 root root - /usr/share/rootfiles/.bash_profile
C /root/.bashrc 644 root root - /usr/share/rootfiles/.bashrc
C /root/.bashrc 600 root root - /usr/share/rootfiles/.bashrc
C /root/.cshrc 644 root root - /usr/share/rootfiles/.cshrc
C /root/.cshrc 600 root root - /usr/share/rootfiles/.cshrc
C /root/.tcshrc 644 root root - /usr/share/rootfiles/.tcshrc
C /root/.tcshrc 600 root root - /usr/share/rootfiles/.tcshrc
EOF
