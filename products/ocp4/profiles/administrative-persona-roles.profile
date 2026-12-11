---
documentation_complete: true

title: 'OpenShift Administrative Persona Roles (DRAFT)'

platform: ocp4

description: |-
    DRAFT profile. Checks that the out-of-the-box upgrade administration RBAC
    roles shipped with OpenShift (upgrade-admin-core and
    upgrade-admin-gatekeeper) have not been widened beyond their intended
    scope. This profile is a work in progress and is not wired into any
    existing benchmark or control file.

selections:
    - apr_upgrade_admin_core
    - apr_upgrade_admin_gatekeeper
