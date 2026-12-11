#!/bin/bash
# remediation = none
yum install -y jq

mkdir -p /kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/clusterroles
cat << EOF > /kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/clusterroles/upgrade-admin-core
{
    "apiVersion": "rbac.authorization.k8s.io/v1",
    "kind": "ClusterRole",
    "metadata": {
        "name": "upgrade-admin-core",
        "annotations": {
            "kubernetes.io/description": "x",
            "rbac.authorization.kubernetes.io/autoupdate": "false"
        }
    },
    "rules": [
        {
            "apiGroups": [
                "config.openshift.io"
            ],
            "resources": [
                "clusterversions"
            ],
            "verbs": [
                "get",
                "list",
                "watch",
                "patch",
                "update"
            ]
        },
        {
            "apiGroups": [
                "config.openshift.io"
            ],
            "resources": [
                "clusteroperators",
                "clusteroperators/status"
            ],
            "verbs": [
                "get",
                "list",
                "watch"
            ]
        },
        {
            "apiGroups": [
                "machineconfiguration.openshift.io"
            ],
            "resources": [
                "machineconfigpools",
                "machineconfigs"
            ],
            "verbs": [
                "get",
                "list",
                "watch"
            ]
        },
        {
            "apiGroups": [
                ""
            ],
            "resources": [
                "nodes"
            ],
            "verbs": [
                "get",
                "list",
                "watch"
            ]
        },
        {
            "apiGroups": [
                ""
            ],
            "resources": [
                "events"
            ],
            "verbs": [
                "get",
                "list",
                "watch"
            ]
        },
        {
            "apiGroups": [
                "updateservice.operator.openshift.io"
            ],
            "resources": [
                "updateservices"
            ],
            "verbs": [
                "get",
                "list",
                "watch"
            ]
        },
        {
            "apiGroups": [
                ""
            ],
            "resources": [
                "secrets"
            ],
            "verbs": [
                "get"
            ]
        }
    ]
}
EOF

jq_filter='[ . as $o | ([ $o.rules[] | {a:((.apiGroups//[])|sort), r:((.resources//[])|sort), v:((.verbs//[])|sort), n:((.resourceNames//[])|sort)} ]|sort) as $actual | ([ ([{"apiGroups":["config.openshift.io"],"resources":["clusterversions"],"verbs":["get","list","watch","patch","update"]},{"apiGroups":["config.openshift.io"],"resources":["clusteroperators","clusteroperators/status"],"verbs":["get","list","watch"]},{"apiGroups":["machineconfiguration.openshift.io"],"resources":["machineconfigpools","machineconfigs"],"verbs":["get","list","watch"]},{"apiGroups":[""],"resources":["nodes"],"verbs":["get","list","watch"]},{"apiGroups":[""],"resources":["events"],"verbs":["get","list","watch"]},{"apiGroups":["updateservice.operator.openshift.io"],"resources":["updateservices"],"verbs":["get","list","watch"]}])[] | {a:((.apiGroups//[])|sort), r:((.resources//[])|sort), v:((.verbs//[])|sort), n:((.resourceNames//[])|sort)} ]|sort) as $expected | (($actual==$expected) and (($o.metadata.annotations["rbac.authorization.kubernetes.io/autoupdate"]//"")=="false")) ]'

# Filtered path: this is what the scan actually reads
filteredpath="/kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/clusterroles/upgrade-admin-core#$(echo -n "/apis/rbac.authorization.k8s.io/v1/clusterroles/upgrade-admin-core$jq_filter" | sha256sum | awk '{print $1}')"

# Populate the filtered path with the jq-filtered result
jq "$jq_filter" "/kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/clusterroles/upgrade-admin-core" > "$filteredpath"
