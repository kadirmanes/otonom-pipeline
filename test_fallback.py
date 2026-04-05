#!/usr/bin/env python3
"""Test fallback file tree generation (no LLM needed)"""
import sys
import os
import json
sys.path.insert(0, os.path.dirname(__file__))

from modules.contract.agent import ContractAgent

test_input = {
    'project_name': 'tercih-test',
    'customer_idea': 'Yapay zeka destekli universite tercih robotu',
}

project_dir = os.path.join(os.path.dirname(__file__), 'output', 'test')
os.makedirs(project_dir, exist_ok=True)

agent = ContractAgent(project_dir)

# Naming mock (for testing fallback only)
naming = {
    'model_names': ['User', 'ExamResult', 'Preference', 'University', 'Department'],
    'schema_names': ['UserCreate', 'ExamResultCreate', 'PreferenceCreate'],
    'router_modules': ['users', 'exams', 'preferences', 'universities', 'departments'],
    'class_map': {}
}

print('=== FALLBACK FILE TREE TEST ===\n')

# Test fallback
print('Calling _fallback_file_tree()...\n')
file_tree = agent._fallback_file_tree(
    'FastAPI',
    'React',
    naming,
    test_input['customer_idea']
)

print(f'Total files generated: {len(file_tree)}\n')

# Check for domain files
print('Checking domain file presence:')
domain_file_paths = {
    'backend/utils/score_calculator.py',
    'backend/services/recommendation_service.py',
    'backend/utils/ai_recommendation.py',
    'scripts/seed_data.py',
    'data/universities.json',
    'data/departments.json'
}

existing_paths = {f.get('path', '') for f in file_tree}
found_domain = 0

for dfp in sorted(domain_file_paths):
    if dfp in existing_paths:
        print(f'   ✓ {dfp}')
        found_domain += 1
    else:
        print(f'   ✗ {dfp}')

print(f'\nDomain files in output: {found_domain}/6')

# Check generic files
print('\n\nGeneric backend files:')
generic_files = [
    'backend/config.py',
    'backend/database.py',
    'backend/models.py',
    'backend/schemas.py',
    'backend/crud.py',
    'backend/main.py'
]

for gf in generic_files:
    if gf in existing_paths:
        print(f'   ✓ {gf}')
    else:
        print(f'   ✗ {gf}')

# Check router files
print('\nRouter files (generated for each module):')
for mod in naming['router_modules']:
    expected = f'backend/routers/{mod}.py'
    if expected in existing_paths:
        print(f'   ✓ {expected}')
    else:
        print(f'   ✗ {expected}')

print(f'\n\n=== SUMMARY ===')
print(f'✓ Domain files: {found_domain}/6')
print(f'✓ Total files: {len(file_tree)}')

# Save for inspection
with open(os.path.join(project_dir, 'fallback_test.json'), 'w', encoding='utf-8') as f:
    json.dump(file_tree, f, indent=2, ensure_ascii=False)
print(f'\nDetailed output saved to: output/test/fallback_test.json')
