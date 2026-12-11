# RBAC prerequisite: auto-remediating the upgrade-admin roles

## Purpose
The `administrative-persona-roles` rules check the `upgrade-admin-core`
(ClusterRole) and `upgrade-admin-gatekeeper` (Role in `openshift-config`).
For the compliance-operator to create or overwrite these roles during
remediation, its ServiceAccount
(`compliance-operator` in `openshift-compliance`) needs extra RBAC.

## When it is needed
This is **opt-in** and **required only if you enable auto-remediation** of
these rules. If you only scan, or apply remediations manually, do not apply it.

## Apply
```
oc apply -f docs/apr_upgrade_admin_rbac/compliance-operator-remediate-apr-upgrade-admin.yaml
```

## Verify
```
oc auth can-i create clusterroles --as=system:serviceaccount:openshift-compliance:compliance-operator
oc auth can-i create roles -n openshift-config --as=system:serviceaccount:openshift-compliance:compliance-operator
oc auth can-i escalate clusterroles --as=system:serviceaccount:openshift-compliance:compliance-operator   # expect: no
```

## Remove afterward
```
oc delete -f docs/apr_upgrade_admin_rbac/compliance-operator-remediate-apr-upgrade-admin.yaml
```

## Rationale
It deliberately avoids `escalate`: it grants only the roles' own permissions
plus role management, so Kubernetes escalation prevention bounds what the
operator can create.
