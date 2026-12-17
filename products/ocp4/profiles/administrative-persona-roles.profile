---
documentation_complete: true

title: 'OpenShift Administrative Persona Roles (DRAFT)'

platform: ocp4

description: |-
    DRAFT profile. Checks that the administrative roles used to operate cluster
    upgrades keep their intended least-privilege scope: the ability to monitor
    and drive OpenShift version upgrades, acknowledge upgrade gates, and read
    the related cluster health and configuration, without granting broad access
    to workloads or cluster configuration. This profile is a work in progress
    and is not wired into any existing benchmark or control file.

selections:
    - rbac_upgrade_admin_core_clusterrole_conforms
    - rbac_upgrade_admin_gatekeeper_role_conforms
