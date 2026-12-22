#!/bin/bash
# variables = var_logind_session_timeout = 5_minutes
source common.sh
{{% if product in ["ol9", "ol10", "rhel9", "rhel10", "sle15", "sle16", "slmicro6"] %}}

# correct value in main config
cat > "$LOGIND_CONF_FILE" << EOM
[Login]
StopIdleSessionSec=300
EOM

cat > "$LOGIND_CONF_DROPIN_FILE" << EOM
[Login]
StopIdleSessionSec=310
EOM
{{% endif %}}
