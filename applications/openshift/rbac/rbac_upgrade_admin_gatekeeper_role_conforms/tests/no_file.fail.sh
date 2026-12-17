#!/bin/bash
# remediation = none
yum install -y jq

mkdir -p /kubernetes-api-resources/apis/rbac.authorization.k8s.io/v1/namespaces/openshift-config/roles
