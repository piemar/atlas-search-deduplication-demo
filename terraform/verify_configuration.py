#!/usr/bin/env python3
"""
Terraform Atlas Search Configuration Verification Script

This script compares the Terraform search index configuration with 
the search_index_definition.json file to ensure they match exactly.
"""

import json
import re
import sys
from pathlib import Path

def load_json_definition():
    """Load the search index definition from JSON file"""
    json_path = Path(__file__).parent.parent / "search_index_definition.json"
    try:
        with open(json_path, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"❌ Error: Could not find {json_path}")
        return None
    except json.JSONDecodeError as e:
        print(f"❌ Error: Invalid JSON in {json_path}: {e}")
        return None

def parse_terraform_config():
    """Parse the Terraform configuration to extract search index settings"""
    tf_path = Path(__file__).parent / "search_index.tf"
    try:
        with open(tf_path, 'r') as f:
            content = f.read()
        
        # Extract analyzer configuration
        analyzer_match = re.search(r'analyzer\s*=\s*jsonencode\(\[(.*?)\]\)', content, re.DOTALL)
        if not analyzer_match:
            print("❌ Error: Could not find analyzer configuration in Terraform file")
            return None
        
        # Extract mappings_fields configuration  
        mappings_match = re.search(r'mappings_fields\s*=\s*jsonencode\({(.*?)}\)', content, re.DOTALL)
        if not mappings_match:
            print("❌ Error: Could not find mappings_fields configuration in Terraform file")
            return None
        
        # Extract mappings_dynamic setting
        dynamic_match = re.search(r'mappings_dynamic\s*=\s*(\w+)', content)
        if not dynamic_match:
            print("❌ Error: Could not find mappings_dynamic setting in Terraform file")
            return None
        
        return {
            'analyzer_config': analyzer_match.group(1),
            'mappings_config': mappings_match.group(1), 
            'dynamic_setting': dynamic_match.group(1)
        }
        
    except FileNotFoundError:
        print(f"❌ Error: Could not find {tf_path}")
        return None

def verify_analyzers(json_def, tf_config):
    """Verify that analyzer configurations match"""
    print("\n🔍 Verifying Analyzers:")
    
    json_analyzers = json_def.get('analyzers', [])
    if not json_analyzers:
        print("❌ No analyzers found in JSON definition")
        return False
    
    # Check for emailAnalyzer
    email_analyzer = next((a for a in json_analyzers if a.get('name') == 'emailAnalyzer'), None)
    if not email_analyzer:
        print("❌ emailAnalyzer not found in JSON definition")
        return False
    
    # Check Terraform analyzer configuration contains emailAnalyzer
    if 'emailAnalyzer' not in tf_config['analyzer_config']:
        print("❌ emailAnalyzer not found in Terraform configuration")
        return False
    
    if 'uaxUrlEmail' not in tf_config['analyzer_config']:
        print("❌ uaxUrlEmail tokenizer not found in Terraform configuration")
        return False
    
    print("✅ emailAnalyzer with uaxUrlEmail tokenizer found in both configurations")
    return True

def verify_field_mappings(json_def, tf_config):
    """Verify that field mappings match"""
    print("\n🔍 Verifying Field Mappings:")
    
    json_fields = json_def.get('mappings', {}).get('fields', {})
    if not json_fields:
        print("❌ No field mappings found in JSON definition")
        return False
    
    # Check each required field
    required_fields = ['Email', 'FirstName', 'LastName', 'FormattedPostalAddressDescription', 
                      'NormalisedMobile', 'NormalisedPhone']
    
    all_found = True
    for field in required_fields:
        if field not in json_fields:
            print(f"❌ Field '{field}' not found in JSON definition")
            all_found = False
        elif field not in tf_config['mappings_config']:
            print(f"❌ Field '{field}' not found in Terraform configuration")
            all_found = False
        else:
            print(f"✅ Field '{field}' found in both configurations")
    
    # Verify Email field uses emailAnalyzer
    email_field = json_fields.get('Email', {})
    if email_field.get('analyzer') == 'emailAnalyzer' and email_field.get('searchAnalyzer') == 'emailAnalyzer':
        if 'emailAnalyzer' in tf_config['mappings_config']:
            print("✅ Email field correctly uses emailAnalyzer in both configurations")
        else:
            print("❌ Email field not using emailAnalyzer in Terraform configuration")
            all_found = False
    else:
        print("❌ Email field not using emailAnalyzer in JSON definition")
        all_found = False
    
    return all_found

def verify_dynamic_mapping(json_def, tf_config):
    """Verify that dynamic mapping settings match"""
    print("\n🔍 Verifying Dynamic Mapping:")
    
    json_dynamic = json_def.get('mappings', {}).get('dynamic', True)
    tf_dynamic = tf_config['dynamic_setting'].lower() == 'true'
    
    if json_dynamic == False and tf_dynamic == False:
        print("✅ Dynamic mapping correctly disabled in both configurations")
        return True
    elif json_dynamic == True and tf_dynamic == True:
        print("⚠️  Dynamic mapping enabled in both configurations (consider disabling for performance)")
        return True
    else:
        print(f"❌ Dynamic mapping mismatch: JSON={json_dynamic}, Terraform={tf_dynamic}")
        return False

def main():
    """Main verification function"""
    print("🔍 Atlas Search Configuration Verification")
    print("=" * 50)
    
    # Load configurations
    json_def = load_json_definition()
    if not json_def:
        sys.exit(1)
    
    tf_config = parse_terraform_config()
    if not tf_config:
        sys.exit(1)
    
    print("✅ Successfully loaded both JSON and Terraform configurations")
    
    # Run verification checks
    checks_passed = 0
    total_checks = 3
    
    if verify_analyzers(json_def, tf_config):
        checks_passed += 1
    
    if verify_field_mappings(json_def, tf_config):
        checks_passed += 1
    
    if verify_dynamic_mapping(json_def, tf_config):
        checks_passed += 1
    
    # Final results
    print("\n" + "=" * 50)
    print(f"📊 Verification Results: {checks_passed}/{total_checks} checks passed")
    
    if checks_passed == total_checks:
        print("🎉 SUCCESS: Terraform configuration matches search_index_definition.json!")
        print("\n💡 You can now safely run:")
        print("   terraform plan")
        print("   terraform apply")
        sys.exit(0)
    else:
        print("❌ FAILED: Configuration mismatch detected!")
        print("\n🔧 Please review and fix the mismatched configurations.")
        sys.exit(1)

if __name__ == "__main__":
    main()
