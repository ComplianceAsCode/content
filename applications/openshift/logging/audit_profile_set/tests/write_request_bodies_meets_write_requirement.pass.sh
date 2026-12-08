#!/bin/bash
# remediation = none
# variables = var_openshift_audit_profile=WriteRequestBodies

api_server_dir=/kubernetes-api-resources/apis/config.openshift.io/v1/apiservers
mkdir -p "$api_server_dir"
cat > "$api_server_dir/cluster" <<'EOF'
spec:
  audit:
    profile: WriteRequestBodies
EOF
