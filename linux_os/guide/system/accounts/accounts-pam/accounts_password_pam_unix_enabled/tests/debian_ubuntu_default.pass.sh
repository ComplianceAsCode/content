#!/bin/bash
# platform = multi_platform_debian,multi_platform_ubuntu

DEBIAN_FRONTEND=noninteractive pam-auth-update --enable unix
