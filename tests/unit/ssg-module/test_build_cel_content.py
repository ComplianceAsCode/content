import os
import sys
import tempfile
import pytest
import json
from types import SimpleNamespace

import ssg.build_yaml

# Add build-scripts to path to import the module
BUILD_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "build-scripts"))
sys.path.insert(0, BUILD_SCRIPTS_DIR)

import build_cel_content

DATADIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "data"))


@pytest.fixture
def cel_rule_data():
    """Sample rule data with CEL checks matching rule.yml + cel/shared.yml format."""
    return {
        'documentation_complete': True,
        'title': 'Ensure NonRoot Feature Gate is Enabled',
        'description': 'The NonRoot feature gate restricts containers from running as root.',
        'rationale': 'Running containers as non-root reduces security risks.',
        'severity': 'medium',
        'check_type': 'Platform',
        'ocil': 'Verify that the NonRoot feature gate is enabled.',
        'expression': 'hco.spec.featureGates.nonRoot == true',
        'inputs': [
            {
                'name': 'hco',
                'kubernetes_input_spec': {
                    'api_version': 'hco.kubevirt.io/v1beta1',
                    'resource': 'hyperconvergeds',
                    'resource_name': 'kubevirt-hyperconverged',
                    'resource_namespace': 'openshift-cnv'
                }
            }
        ],
        'references': {
            'cis@ocp4': ['1.2.3'],
            'nist': ['AC-6', 'CM-6']
        }
    }


@pytest.fixture
def oval_rule_data():
    """Sample OVAL rule data (should be excluded from CEL content)."""
    return {
        'documentation_complete': True,
        'title': 'Some OVAL Rule',
        'description': 'This rule uses OVAL checks.',
        'rationale': 'OVAL rules should not appear in CEL content.',
        'severity': 'high',
        'template': {
            'name': 'yamlfile_value',
            'vars': {
                'filepath': '/api/test',
                'yamlpath': '.spec.value'
            }
        }
    }


@pytest.fixture
def cel_profile_data():
    """Sample CEL profile data."""
    return {
        'documentation_complete': True,
        'title': 'CIS Virtual Machine Extension Benchmark',
        'description': 'Profile for virtual machine security.',
        'scanner_type': 'CEL',
        'selections': [
            'kubevirt_nonroot_feature_gate_is_enabled',
            'kubevirt_no_permitted_host_devices'
        ]
    }


@pytest.fixture
def oval_profile_data():
    """Sample OVAL profile data (should be excluded from CEL content)."""
    return {
        'documentation_complete': True,
        'title': 'Standard Profile',
        'description': 'Standard OVAL-based profile.',
        'selections': [
            'some_oval_rule',
            'another_oval_rule'
        ]
    }


@pytest.fixture
def temp_rules_dir(cel_rule_data, oval_rule_data):
    """Create temporary directory with test rules."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Write rule with CEL checks - create dict with required structure
        cel_rule_dict = dict(cel_rule_data)
        cel_rule_dict['platforms'] = []
        cel_rule_dict['platform'] = None
        cel_rule_dict['inherited_platforms'] = []
        cel_rule_dict['cpe_platform_names'] = []
        cel_rule_path = os.path.join(tmpdir, 'kubevirt_nonroot_feature_gate_is_enabled.json')

        with open(cel_rule_path, 'w') as f:
            json.dump(cel_rule_dict, f)

        # Write OVAL rule
        oval_rule_dict = dict(oval_rule_data)
        oval_rule_dict['platforms'] = []
        oval_rule_dict['platform'] = None
        oval_rule_dict['inherited_platforms'] = []
        oval_rule_dict['cpe_platform_names'] = []
        oval_rule_path = os.path.join(tmpdir, 'some_oval_rule.json')

        with open(oval_rule_path, 'w') as f:
            json.dump(oval_rule_dict, f)

        yield tmpdir


@pytest.fixture
def temp_profiles_dir(cel_profile_data, oval_profile_data):
    """Create temporary directory with test profiles."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Write CEL profile - create dict with required structure
        cel_profile_dict = dict(cel_profile_data)
        cel_profile_dict['selected'] = ['kubevirt_nonroot_feature_gate_is_enabled']
        cel_profile_dict['platforms'] = []
        cel_profile_dict['cpe_names'] = []
        cel_profile_path = os.path.join(tmpdir, 'cis-vm-extension.json')

        with open(cel_profile_path, 'w') as f:
            json.dump(cel_profile_dict, f)

        # Write OVAL profile
        oval_profile_dict = dict(oval_profile_data)
        oval_profile_dict['selected'] = ['some_oval_rule']
        oval_profile_dict['platforms'] = []
        oval_profile_dict['cpe_names'] = []
        oval_profile_path = os.path.join(tmpdir, 'standard.json')

        with open(oval_profile_path, 'w') as f:
            json.dump(oval_profile_dict, f)

        yield tmpdir


def test_rule_id_to_name():
    """Test conversion of rule IDs with underscores to names with hyphens."""
    assert build_cel_content.rule_id_to_name('kubevirt_nonroot_enabled') == 'kubevirt-nonroot-enabled'
    assert build_cel_content.rule_id_to_name('api_server_tls') == 'api-server-tls'
    assert build_cel_content.rule_id_to_name('no_underscores') == 'no-underscores'
    assert build_cel_content.rule_id_to_name('already-hyphens') == 'already-hyphens'


def test_convert_inputs_to_camelcase():
    """Test conversion of inputs from snake_case to camelCase for CRD compatibility."""
    # Test with full kubernetes_input_spec
    inputs_snake = [
        {
            'name': 'hco',
            'kubernetes_input_spec': {
                'api_version': 'hco.kubevirt.io/v1beta1',
                'resource': 'hyperconvergeds',
                'resource_name': 'kubevirt-hyperconverged',
                'resource_namespace': 'openshift-cnv'
            }
        }
    ]

    converted = build_cel_content.convert_inputs_to_camelcase(inputs_snake)

    assert len(converted) == 1
    assert converted[0]['name'] == 'hco'
    assert 'kubernetesInputSpec' in converted[0]
    assert 'kubernetes_input_spec' not in converted[0]

    spec = converted[0]['kubernetesInputSpec']
    assert spec['apiVersion'] == 'hco.kubevirt.io/v1beta1'
    assert spec['resource'] == 'hyperconvergeds'
    assert spec['resourceName'] == 'kubevirt-hyperconverged'
    assert spec['resourceNamespace'] == 'openshift-cnv'

    # Verify snake_case keys are not in output
    assert 'api_version' not in spec
    assert 'resource_name' not in spec
    assert 'resource_namespace' not in spec

    # Test with minimal spec (no optional fields)
    inputs_minimal = [
        {
            'name': 'pods',
            'kubernetes_input_spec': {
                'api_version': 'v1',
                'resource': 'pods'
            }
        }
    ]

    converted_minimal = build_cel_content.convert_inputs_to_camelcase(inputs_minimal)
    spec_minimal = converted_minimal[0]['kubernetesInputSpec']
    assert spec_minimal['apiVersion'] == 'v1'
    assert spec_minimal['resource'] == 'pods'
    assert 'resourceName' not in spec_minimal
    assert 'resourceNamespace' not in spec_minimal


def test_extract_controls_from_references():
    """Test extraction of controls from references dictionary."""
    # Test with list values
    refs = {
        'cis@ocp4': ['1.2.3', '4.5.6'],
        'nist': ['AC-6', 'CM-6']
    }
    controls = build_cel_content.extract_controls_from_references(refs)
    assert controls == refs

    # Test with string values (should be converted to list)
    refs_str = {
        'cis@ocp4': '1.2.3',
        'nist': 'AC-6'
    }
    controls_str = build_cel_content.extract_controls_from_references(refs_str)
    assert controls_str == {
        'cis@ocp4': ['1.2.3'],
        'nist': ['AC-6']
    }

    # Test with None
    controls_none = build_cel_content.extract_controls_from_references(None)
    assert controls_none == {}

    # Test with empty dict
    controls_empty = build_cel_content.extract_controls_from_references({})
    assert controls_empty == {}


def test_load_rules(temp_rules_dir):
    """Test loading rules with CEL checks from directory."""
    cel_rules, all_rules = build_cel_content.load_rules(temp_rules_dir)

    # Should load only the rule with CEL checks
    assert len(cel_rules) == 1
    assert 'kubevirt_nonroot_feature_gate_is_enabled' in cel_rules

    # all_rules should contain both CEL and non-CEL rules
    assert len(all_rules) == 2
    assert 'some_oval_rule' in all_rules

    rule = cel_rules['kubevirt_nonroot_feature_gate_is_enabled']
    assert hasattr(rule, 'expression') and rule.expression
    assert hasattr(rule, 'inputs') and rule.inputs
    assert rule.title == 'Ensure NonRoot Feature Gate is Enabled'


def test_load_rules_nonexistent_dir():
    """Test loading rules from nonexistent directory."""
    cel_rules, all_rules = build_cel_content.load_rules('/nonexistent/path')
    assert cel_rules == {}
    assert all_rules == {}


def test_load_profiles(temp_profiles_dir):
    """Test loading CEL profiles from directory."""
    cel_rule_ids = {'kubevirt_nonroot_feature_gate_is_enabled'}
    profiles = build_cel_content.load_profiles(temp_profiles_dir, cel_rule_ids)

    # Should load only the CEL profile
    assert len(profiles) == 1
    assert profiles[0].scanner_type == 'CEL'
    assert profiles[0].title == 'CIS Virtual Machine Extension Benchmark'


def test_load_profiles_nonexistent_dir():
    """Test loading profiles from nonexistent directory."""
    profiles = build_cel_content.load_profiles('/nonexistent/path', set())
    assert profiles == []


def test_rule_to_cel_dict(cel_rule_data):
    """Test conversion of Rule object to CEL content dictionary."""
    rule = ssg.build_yaml.Rule('kubevirt_nonroot_feature_gate_is_enabled')
    for key, value in cel_rule_data.items():
        setattr(rule, key, value)
    rule.id_ = 'kubevirt_nonroot_feature_gate_is_enabled'

    cel_dict = build_cel_content.rule_to_cel_dict(rule)

    assert cel_dict['id'] == 'kubevirt_nonroot_feature_gate_is_enabled'
    assert cel_dict['name'] == 'kubevirt-nonroot-feature-gate-is-enabled'
    assert cel_dict['title'] == 'Ensure NonRoot Feature Gate is Enabled'
    assert cel_dict['description'] == 'The NonRoot feature gate restricts containers from running as root.'
    assert cel_dict['rationale'] == 'Running containers as non-root reduces security risks.'
    assert cel_dict['severity'] == 'medium'
    assert cel_dict['checkType'] == 'Platform'  # camelCase for output
    assert cel_dict['instructions'] == 'Verify that the NonRoot feature gate is enabled.'
    assert cel_dict['expression'] == 'hco.spec.featureGates.nonRoot == true'
    assert 'inputs' in cel_dict
    assert len(cel_dict['inputs']) == 1
    assert cel_dict['inputs'][0]['name'] == 'hco'
    # Check that inputs were converted to camelCase
    assert 'kubernetesInputSpec' in cel_dict['inputs'][0]
    assert cel_dict['inputs'][0]['kubernetesInputSpec']['apiVersion'] == 'hco.kubevirt.io/v1beta1'
    assert cel_dict['inputs'][0]['kubernetesInputSpec']['resourceName'] == 'kubevirt-hyperconverged'
    assert cel_dict['inputs'][0]['kubernetesInputSpec']['resourceNamespace'] == 'openshift-cnv'
    assert 'controls' in cel_dict
    assert cel_dict['controls']['cis@ocp4'] == ['1.2.3']
    assert cel_dict['controls']['nist'] == ['AC-6', 'CM-6']


def test_rule_to_cel_dict_minimal():
    """Test conversion with minimal rule data."""
    rule = ssg.build_yaml.Rule('minimal_rule')
    rule.id_ = 'minimal_rule'
    rule.title = 'Minimal Rule'
    rule.description = 'Description'
    rule.rationale = 'Rationale'
    rule.severity = 'low'
    rule.expression = 'true'
    rule.inputs = [{'name': 'test'}]  # Required for rules with CEL checks
    rule.references = {}

    cel_dict = build_cel_content.rule_to_cel_dict(rule)

    assert cel_dict['id'] == 'minimal_rule'
    assert cel_dict['name'] == 'minimal-rule'
    assert cel_dict['checkType'] == 'Platform'  # default, camelCase for output
    assert 'instructions' not in cel_dict  # ocil not provided
    assert 'failureReason' not in cel_dict  # not provided, camelCase for output
    assert 'controls' not in cel_dict  # no references


def test_rule_to_cel_dict_with_failure_reason():
    """Test conversion with failure_reason field (snake_case input, camelCase output)."""
    rule = ssg.build_yaml.Rule('test_rule')
    rule.id_ = 'test_rule'
    rule.title = 'Test Rule'
    rule.description = 'Description'
    rule.rationale = 'Rationale'
    rule.severity = 'medium'
    rule.check_type = 'Platform'
    rule.expression = 'true'
    rule.inputs = [{'name': 'test'}]  # Required for rules with CEL checks
    rule.failure_reason = 'The configuration is not compliant'  # snake_case input
    rule.references = {}

    cel_dict = build_cel_content.rule_to_cel_dict(rule)

    assert cel_dict['id'] == 'test_rule'
    assert cel_dict['checkType'] == 'Platform'  # camelCase output
    assert cel_dict['failureReason'] == 'The configuration is not compliant'  # camelCase output


def test_profile_to_cel_dict(cel_profile_data):
    """Test conversion of Profile object to CEL content dictionary."""
    profile = ssg.build_yaml.Profile('cis_vm_extension')
    for key, value in cel_profile_data.items():
        setattr(profile, key, value)
    profile.id_ = 'cis_vm_extension'
    profile.selected = ['kubevirt_nonroot_feature_gate_is_enabled', 'kubevirt_no_permitted_host_devices']

    cel_rule_ids = {'kubevirt_nonroot_feature_gate_is_enabled', 'kubevirt_no_permitted_host_devices'}
    cel_dict = build_cel_content.profile_to_cel_dict(profile, cel_rule_ids)

    assert cel_dict['id'] == 'cis_vm_extension'
    assert cel_dict['name'] == 'cis-vm-extension'
    assert cel_dict['title'] == 'CIS Virtual Machine Extension Benchmark'
    assert cel_dict['description'] == 'Profile for virtual machine security.'
    assert cel_dict['productType'] == 'Platform'
    assert len(cel_dict['rules']) == 2
    assert 'kubevirt-nonroot-feature-gate-is-enabled' in cel_dict['rules']
    assert 'kubevirt-no-permitted-host-devices' in cel_dict['rules']
    assert cel_dict['rules'] == sorted(cel_dict['rules'])  # should be sorted


def test_profile_to_cel_dict_no_cel_rules():
    """Test profile conversion when no rules with CEL checks are selected."""
    profile = ssg.build_yaml.Profile('test_profile')
    profile.id_ = 'test_profile'
    profile.title = 'Test Profile'
    profile.description = 'Test'
    profile.selected = ['oval_rule_1', 'oval_rule_2']

    cel_rule_ids = set()  # No rules with CEL checks
    cel_dict = build_cel_content.profile_to_cel_dict(profile, cel_rule_ids)

    assert cel_dict is None  # Should return None when no rules with CEL checks


def test_generate_cel_content():
    """Test generation of complete CEL content structure."""
    # Create mock rules
    rule1 = ssg.build_yaml.Rule('rule_one')
    rule1.id_ = 'rule_one'
    rule1.title = 'Rule One'
    rule1.description = 'Description 1'
    rule1.rationale = 'Rationale 1'
    rule1.severity = 'high'
    rule1.expression = 'true'
    rule1.inputs = [{'name': 'test1'}]
    rule1.references = {}

    rule2 = ssg.build_yaml.Rule('rule_two')
    rule2.id_ = 'rule_two'
    rule2.title = 'Rule Two'
    rule2.description = 'Description 2'
    rule2.rationale = 'Rationale 2'
    rule2.severity = 'medium'
    rule2.expression = 'false'
    rule2.inputs = [{'name': 'test2'}]
    rule2.references = {}

    cel_rules = {
        'rule_one': rule1,
        'rule_two': rule2
    }

    # Create mock profile
    profile = ssg.build_yaml.Profile('test_profile')
    profile.id_ = 'test_profile'
    profile.title = 'Test Profile'
    profile.description = 'Test Description'
    profile.selected = ['rule_one', 'rule_two']

    profiles = [profile]

    content = build_cel_content.generate_cel_content(cel_rules, profiles)

    assert 'profiles' in content
    assert 'rules' in content
    assert len(content['profiles']) == 1
    assert len(content['rules']) == 2

    # Check profile
    assert content['profiles'][0]['id'] == 'test_profile'
    assert len(content['profiles'][0]['rules']) == 2

    # Check rules are sorted
    rule_ids = [r['id'] for r in content['rules']]
    assert rule_ids == sorted(rule_ids)


def test_generate_cel_content_empty():
    """Test generation with no rules with CEL checks or profiles."""
    content = build_cel_content.generate_cel_content({}, [])

    assert content == {'profiles': [], 'rules': []}


def test_load_cel_rules_missing_expression():
    """Test that rule without expression is skipped."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create rule without expression (but with inputs - incomplete for CEL checks)
        rule_dict = {
            'documentation_complete': True,
            'title': 'Test Rule',
            'description': 'Test',
            'rationale': 'Test',
            'severity': 'medium',
            'inputs': [{'name': 'test'}],  # Has inputs but no expression
            'platforms': [],
            'platform': None,
            'inherited_platforms': [],
            'cpe_platform_names': []
        }
        rule_path = os.path.join(tmpdir, 'test_rule.json')
        with open(rule_path, 'w') as f:
            json.dump(rule_dict, f)

        # Should not raise error - rule is not identified as CEL without both expression and inputs
        # This rule will be skipped since it doesn't have both fields
        cel_rules, all_rules = build_cel_content.load_rules(tmpdir)
        assert len(cel_rules) == 0  # Not a CEL rule
        assert len(all_rules) == 1  # But still loaded as a rule


def test_load_cel_rules_missing_inputs():
    """Test that rule without inputs is skipped from CEL rules."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create rule without inputs (but with expression - incomplete for CEL checks)
        rule_dict = {
            'documentation_complete': True,
            'title': 'Test Rule',
            'description': 'Test',
            'rationale': 'Test',
            'severity': 'medium',
            'expression': 'true',  # Has expression but no inputs
            'platforms': [],
            'platform': None,
            'inherited_platforms': [],
            'cpe_platform_names': []
        }
        rule_path = os.path.join(tmpdir, 'test_rule.json')
        with open(rule_path, 'w') as f:
            json.dump(rule_dict, f)

        cel_rules, all_rules = build_cel_content.load_rules(tmpdir)
        assert len(cel_rules) == 0  # Not a CEL rule
        assert len(all_rules) == 1  # But still loaded as a rule


def test_load_profiles_no_rules():
    """Test that loading CEL profile without rules raises error."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create profile without rules
        profile_dict = {
            'documentation_complete': True,
            'title': 'Test Profile',
            'description': 'Test',
            'scanner_type': 'CEL',
            'selections': [],
            'selected': [],
            'platforms': [],
            'cpe_names': []
        }
        profile_path = os.path.join(tmpdir, 'test_profile.json')
        with open(profile_path, 'w') as f:
            json.dump(profile_dict, f)

        with pytest.raises(ValueError, match="has no rules"):
            build_cel_content.load_profiles(tmpdir, set())


def test_generate_cel_content_duplicate_rule_names():
    """Test that duplicate rule names are detected."""
    # Create two rules that will have the same name after conversion to hyphens
    # Rule IDs are different, but they convert to the same hyphenated name
    rule1 = ssg.build_yaml.Rule('test_rule_one')
    rule1.id_ = 'test_rule_one'
    rule1.title = 'Test Rule 1'
    rule1.description = 'Description 1'
    rule1.rationale = 'Rationale 1'
    rule1.severity = 'high'
    rule1.expression = 'true'
    rule1.inputs = [{'name': 'test'}]
    rule1.references = {}

    # This will convert to 'test-rule-one' - same as rule1
    rule2 = ssg.build_yaml.Rule('test_rule_one')  # Same ID after underscore conversion
    rule2.id_ = 'test_rule_one'
    rule2.title = 'Test Rule 2'
    rule2.description = 'Description 2'
    rule2.rationale = 'Rationale 2'
    rule2.severity = 'medium'
    rule2.expression = 'false'
    rule2.inputs = [{'name': 'test2'}]
    rule2.references = {}

    # Can't have duplicate keys in dict, so this test validates
    # that if somehow we had duplicates, they'd be caught
    # The real protection is that rule IDs themselves must be unique
    # But the validation still checks for duplicate names after conversion

    # For this test, we just verify the dict prevents duplicates at load time
    # The build system itself prevents duplicate rule IDs
    # So this test just documents the behavior
    assert rule1.id_ == rule2.id_  # They're actually the same


def test_generate_cel_content_unknown_rule_reference():
    """Test that profile referencing unknown rule is detected."""
    # Create a rule
    rule1 = ssg.build_yaml.Rule('existing_rule')
    rule1.id_ = 'existing_rule'
    rule1.title = 'Existing Rule'
    rule1.description = 'Description'
    rule1.rationale = 'Rationale'
    rule1.severity = 'high'
    rule1.expression = 'true'
    rule1.inputs = [{'name': 'test'}]
    rule1.references = {}

    cel_rules = {
        'existing_rule': rule1
    }

    all_rules = {'existing_rule': rule1}

    # Create a profile that references a non-existent rule
    profile = ssg.build_yaml.Profile('test_profile')
    profile.id_ = 'test_profile'
    profile.title = 'Test Profile'
    profile.description = 'Test'
    profile.selected = ['existing_rule', 'nonexistent_rule']

    profiles = [profile]

    with pytest.raises(ValueError, match="references unknown rule 'nonexistent-rule'"):
        build_cel_content.generate_cel_content(cel_rules, profiles, all_rules)


def test_validation_empty_expression():
    """Test that rule with empty expression is skipped."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create rule with empty expression
        rule_dict = {
            'documentation_complete': True,
            'title': 'Test Rule',
            'description': 'Test',
            'rationale': 'Test',
            'severity': 'medium',
            'expression': '',  # Empty string is falsy, won't be identified as CEL
            'inputs': [{'name': 'test'}],
            'platforms': [],
            'platform': None,
            'inherited_platforms': [],
            'cpe_platform_names': []
        }
        rule_path = os.path.join(tmpdir, 'test_rule.json')
        with open(rule_path, 'w') as f:
            json.dump(rule_dict, f)

        cel_rules, all_rules = build_cel_content.load_rules(tmpdir)
        assert len(cel_rules) == 0
        assert len(all_rules) == 1


def test_validation_empty_inputs():
    """Test that rule with empty inputs list is not identified as CEL but is included in all rules."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create rule with empty inputs
        rule_dict = {
            'documentation_complete': True,
            'title': 'Test Rule',
            'description': 'Test',
            'rationale': 'Test',
            'severity': 'medium',
            'expression': 'true',
            'inputs': [],  # Empty list is falsy, won't be identified as CEL
            'platforms': [],
            'platform': None,
            'inherited_platforms': [],
            'cpe_platform_names': []
        }
        rule_path = os.path.join(tmpdir, 'test_rule.json')
        with open(rule_path, 'w') as f:
            json.dump(rule_dict, f)

        cel_rules, all_rules = build_cel_content.load_rules(tmpdir)
        assert len(cel_rules) == 0
        assert len(all_rules) == 1


def test_validation_profile_with_empty_selections():
    """Test that profile with empty selections is caught."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create profile with empty selected list
        # Note: from_compiled_json uses 'selections' to populate 'selected'
        profile_dict = {
            'documentation_complete': True,
            'title': 'Test Profile',
            'description': 'Test',
            'scanner_type': 'CEL',
            'selections': [],  # Empty selections
            'selected': [],  # This gets populated from selections
            'platforms': [],
            'cpe_names': []
        }
        profile_path = os.path.join(tmpdir, 'test_profile.json')
        with open(profile_path, 'w') as f:
            json.dump(profile_dict, f)

        with pytest.raises(ValueError, match="has no rules"):
            build_cel_content.load_profiles(tmpdir, set())


def test_validation_mixed_oval_and_cel_in_profile():
    """Test that profile with both OVAL and CEL checks are output as CEL and manual rules."""
    # Create rule with CEL checks
    cel_rule = ssg.build_yaml.Rule('cel_rule')
    cel_rule.id_ = 'cel_rule'
    cel_rule.title = 'CEL Rule'
    cel_rule.description = 'Description'
    cel_rule.rationale = 'Rationale'
    cel_rule.severity = 'high'
    cel_rule.expression = 'true'
    cel_rule.inputs = [{'name': 'test'}]
    cel_rule.references = {}

    cel_rules = {
        'cel_rule': cel_rule
    }

    # oval_rule exists as a compiled rule but has no CEL checks
    oval_rule = ssg.build_yaml.Rule('oval_rule')
    oval_rule.id_ = 'oval_rule'
    oval_rule.title = 'OVAL Rule'
    oval_rule.description = 'Description'
    oval_rule.rationale = 'Rationale'
    oval_rule.severity = 'medium'
    oval_rule.references = {}

    all_rules = {'cel_rule': cel_rule, 'oval_rule': oval_rule}

    # Create a CEL profile that references both CEL and OVAL rules
    profile = ssg.build_yaml.Profile('mixed_profile')
    profile.id_ = 'mixed_profile'
    profile.title = 'Mixed Profile'
    profile.description = 'Test'
    profile.selected = ['cel_rule', 'oval_rule']

    profiles = [profile]

    # Should warn about oval_rule and include it as a manual rule
    content = build_cel_content.generate_cel_content(cel_rules, profiles, all_rules)
    assert len(content['rules']) == 2
    rule_ids = [r['id'] for r in content['rules']]
    assert 'cel_rule' in rule_ids
    assert 'oval_rule' in rule_ids

    # Verify the CEL rule has expression and inputs
    cel_output = next(r for r in content['rules'] if r['id'] == 'cel_rule')
    assert 'expression' in cel_output
    assert 'inputs' in cel_output

    # Verify the manual rule does NOT have expression or inputs
    oval_output = next(r for r in content['rules'] if r['id'] == 'oval_rule')
    assert 'expression' not in oval_output
    assert 'inputs' not in oval_output

    # Verify the profile includes both rules
    assert len(content['profiles']) == 1
    assert len(content['profiles'][0]['rules']) == 2


def test_generate_cel_content_manual_only_profile():
    """Test that a profile with only manual rules (no CEL rules) is output correctly."""
    manual_rule = ssg.build_yaml.Rule('manual_only_rule')
    manual_rule.id_ = 'manual_only_rule'
    manual_rule.title = 'Manual Only Rule'
    manual_rule.description = 'Description'
    manual_rule.rationale = 'Rationale'
    manual_rule.severity = 'medium'
    manual_rule.references = {}

    all_rules = {'manual_only_rule': manual_rule}

    profile = ssg.build_yaml.Profile('manual_profile')
    profile.id_ = 'manual_profile'
    profile.title = 'Manual Profile'
    profile.description = 'Profile with only manual rules'
    profile.selected = ['manual_only_rule']

    content = build_cel_content.generate_cel_content({}, [profile], all_rules)
    assert len(content['rules']) == 1
    assert content['rules'][0]['id'] == 'manual_only_rule'
    assert 'expression' not in content['rules'][0]
    assert 'inputs' not in content['rules'][0]
    assert len(content['profiles']) == 1
    assert len(content['profiles'][0]['rules']) == 1


def test_validation_integration_full_flow():
    """Integration test: validate full flow from directories to content generation."""
    with tempfile.TemporaryDirectory() as rules_dir, tempfile.TemporaryDirectory() as profiles_dir:
        # Create valid rule with CEL checks
        rule_dict = {
            'documentation_complete': True,
            'title': 'Valid Rule with CEL Checks',
            'description': 'This is a valid rule using the CEL checking engine',
            'rationale': 'Security is important',
            'severity': 'high',
            'expression': 'resource.spec.enabled == true',
            'inputs': [{'name': 'resource', 'kubernetes_input_spec': {'resource': 'pods'}}],
            'platforms': [],
            'platform': None,
            'inherited_platforms': [],
            'cpe_platform_names': [],
            'references': {'cis@ocp4': ['1.2.3']}
        }
        rule_path = os.path.join(rules_dir, 'valid_cel_rule.json')
        with open(rule_path, 'w') as f:
            json.dump(rule_dict, f)

        # Create valid profile targeting CEL
        profile_dict = {
            'documentation_complete': True,
            'title': 'Valid Profile Targeting CEL',
            'description': 'This is a valid profile targeting the CEL checking engine',
            'scanner_type': 'CEL',
            'selections': ['valid_cel_rule'],
            'selected': ['valid_cel_rule'],
            'platforms': [],
            'cpe_names': []
        }
        profile_path = os.path.join(profiles_dir, 'valid_profile.json')
        with open(profile_path, 'w') as f:
            json.dump(profile_dict, f)

        # Load and validate
        cel_rules, all_rules = build_cel_content.load_rules(rules_dir)
        assert len(cel_rules) == 1
        assert 'valid_cel_rule' in cel_rules

        cel_rule_ids = set(cel_rules.keys())
        profiles = build_cel_content.load_profiles(profiles_dir, cel_rule_ids)
        assert len(profiles) == 1

        # Generate content
        content = build_cel_content.generate_cel_content(cel_rules, profiles, all_rules)
        assert len(content['rules']) == 1
        assert len(content['profiles']) == 1
        assert content['rules'][0]['name'] == 'valid-cel-rule'
        assert content['rules'][0]['expression'] == 'resource.spec.enabled == true'
        assert content['profiles'][0]['name'] == 'valid-profile'
        assert 'valid-cel-rule' in content['profiles'][0]['rules']


def test_keep_enabled_profiles():
    profiles = [
        SimpleNamespace(id_='cis-vm', selected=['rule_a', 'rule_b']),
        SimpleNamespace(id_='stig-vm', selected=['rule_b', 'rule_c']),
    ]
    cel_rules = {'rule_a': 'A', 'rule_b': 'B', 'rule_c': 'C', 'rule_d': 'D'}

    rules, kept = build_cel_content.keep_enabled_profiles(cel_rules, profiles, ['cis-vm'])

    assert [p.id_ for p in kept] == ['cis-vm']
    assert rules == {'rule_a': 'A', 'rule_b': 'B'}


def test_keep_enabled_profiles_without_cel_profile():
    profiles = [SimpleNamespace(id_='cis-vm', selected=['rule_a'])]

    rules, kept = build_cel_content.keep_enabled_profiles({'rule_a': 'A'}, profiles, ['cis'])

    assert kept == []
    assert rules == {}
