#!/bin/bash
# remediation = none
yum install -y jq

mkdir -p /kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/namespaces/openshift-config/roles
cat << EOF > /kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/namespaces/openshift-config/roles/upgrade-admin-gatekeeper
{
    "apiVersion": "rbac.authorization.k8s.io/v1",
    "kind": "Role",
    "metadata": {
        "name": "upgrade-admin-gatekeeper",
        "namespace": "openshift-config",
        "annotations": {
            "kubernetes.io/description": "x",
            "rbac.authorization.kubernetes.io/autoupdate": "false"
        }
    },
    "rules": [
        {
            "apiGroups": [
                ""
            ],
            "resources": [
                "configmaps"
            ],
            "resourceNames": [
                "admin-acks"
            ],
            "verbs": [
                "get",
                "patch",
                "update",
                "delete"
            ]
        },
        {
            "apiGroups": [
                ""
            ],
            "resources": [
                "configmaps"
            ],
            "resourceNames": [
                "admin-gates"
            ],
            "verbs": [
                "get",
                "list",
                "watch"
            ]
        }
    ]
}
EOF

jq_filter='[ . as $o | ([ $o.rules[] | {a:((.apiGroups//[])|sort), r:((.resources//[])|sort), v:((.verbs//[])|sort), n:((.resourceNames//[])|sort)} ]|sort) as $actual | ([ ([{"apiGroups":[""],"resources":["configmaps"],"resourceNames":["admin-acks"],"verbs":["get","patch","update"]},{"apiGroups":[""],"resources":["configmaps"],"resourceNames":["admin-gates"],"verbs":["get","list","watch"]}])[] | {a:((.apiGroups//[])|sort), r:((.resources//[])|sort), v:((.verbs//[])|sort), n:((.resourceNames//[])|sort)} ]|sort) as $expected | (($actual==$expected) and (($o.metadata.annotations["rbac.authorization.kubernetes.io/autoupdate"]//"")=="false")) ]'

# Filtered path: this is what the scan actually reads
filteredpath="/kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/namespaces/openshift-config/roles/upgrade-admin-gatekeeper#$(echo -n "/apis/rbac.authorization.k8s.io/v1/namespaces/openshift-config/roles/upgrade-admin-gatekeeper$jq_filter" | sha256sum | awk '{print $1}')"

# Populate the filtered path with the jq-filtered result
jq "$jq_filter" "/kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/namespaces/openshift-config/roles/upgrade-admin-gatekeeper" > "$filteredpath"
