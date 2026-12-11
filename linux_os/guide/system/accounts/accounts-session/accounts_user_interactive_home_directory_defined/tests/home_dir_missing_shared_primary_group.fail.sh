#!/bin/bash

# An interactive user can have a UID above UID_MIN and a shared low primary GID.
groupadd -g 500 cac_shared
useradd -u 2000 -g cac_shared -M -s /bin/bash cac_shared_home
sed -i '/^cac_shared_home:/s|:[^:]*:/bin/bash$|::/bin/bash|' /etc/passwd
