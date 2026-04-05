#!/usr/bin/env python3
"""Full contract agent test for file tree generation"""
import sys
import os
import json
sys.path.insert(0, os.path.dirname(__file__))

from modules.contract.agent import ContractAgent

# tercih projesi için complete test input
test_input = {
    'project_name': 'tercih-test',
    'customer_idea': 'Yapay zeka destekli universite tercih robotu. Ogrencinin TYT AYT sinavinda dogru sayisini girer. Sistem SAY/EA/SOZ/DIL puanini hesaplar. Kisisel sorular sorar ve taban puan veri tabaninda eslestirmek ile universiteler oneri uretir.',
    'tech_stack': {
        'backend': {'technology': 'FastAPI'},
        'frontend': {'technology': 'React'},
        'database': {'technology': 'PostgreSQL'}
    },
    'database_schema': {
        'tables': [
            {'name': 'users'},
            {'name': 'exam_results'},
            {'name': 'preferences'},
            {'name': 'universities'},
            {'name': 'departments'}
        ]
    },
    'api_endpoints': [],
    'functional_requirements': []
}

project_dir = os.path.join(os.path.dirname(__file__), 'output', 'test')
os.makedirs(project_dir, exist_ok=True)

agent = ContractAgent(project_dir)

print('=== GENERATE FILE TREE TEST ===\n')

# Run naming
print('1. Generating naming...')
naming = agent._generate_naming(
    test_input['database_schema']['tables'],
    test_input['api_endpoints'],
    test_input['customer_idea']
)
print(f'   Models: {len(naming.get("model_names", []))} - {naming.get("model_names", [])[:5]}...')

# Run file tree generation
print('\n2. Generating file tree...')
file_tree = agent._generate_file_tree(
    'FastAPI',
    'React',
    'PostgreSQL',
    naming,
    test_input['api_endpoints'],
    test_input['functional_requirements'],
    test_input['customer_idea']
)

print(f'   Total files: {len(file_tree)}')

# Check for domain files
print('\n3. Checking domain file presence...')
domain_file_paths = [
    'backend/utils/score_calculator.py',
    'backend/services/recommendation_service.py',
    'backend/utils/ai_recommendation.py',
    'scripts/seed_data.py',
    'data/universities.json',
    'data/departments.json'
]

existing_paths = {f.get('path', '') for f in file_tree}

for dfp in domain_file_paths:
    if dfp in existing_paths:
        print(f'   ✓ {dfp}')
        # Find and print exports
        for f in file_tree:
            if f.get('path') == dfp:
                exports = f.get('exports', [])
                print(f'      Exports: {exports}')
                break
    else:
        print(f'   ✗ MISSING: {dfp}')

# Check models.py
print('\n4. Checking models.py exports...')
for f in file_tree:
    if f['path'] == 'backend/models.py':
        exports = f.get('exports', [])
        print(f'   Models defined: {exports}')
        print(f'   Count: {len(exports)}')
        if len(exports) < 9:
            print(f'   ⚠️ WARNING: Only {len(exports)}/9 domain models found!')
        break

# Output summary
print('\n=== SUMMARY ===')
domain_count = len([p for p in existing_paths if any(dp in p for dp in domain_file_paths)])
print(f'Domain files in output: {domain_count}/6')
print(f'Total files: {len(file_tree)}')

# Save to file for inspection
with open(os.path.join(project_dir, 'file_tree_test.json'), 'w', encoding='utf-8') as f:
    json.dump(file_tree, f, indent=2, ensure_ascii=False)
print(f'\nFull file tree saved to: file_tree_test.json')
