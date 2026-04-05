#!/usr/bin/env python3
"""Debug script for contract agent domain file detection"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from modules.contract.agent import ContractAgent

# tercih projesi için test input
test_idea = 'Yapay zeka destekli kisisel universite tercih robotu TYT AYT sinavinda hangi bolumden kac dogru yaptigini girer'

project_dir = os.path.join(os.path.dirname(__file__), 'output', 'test')
os.makedirs(project_dir, exist_ok=True)

agent = ContractAgent(project_dir)
print('=== DOMAIN DETECTION TEST ===')
print(f'Input idea: {test_idea[:80]}...\n')

# Test 1: Domain Models
domain_models = agent._get_domain_models(test_idea)
print(f'✓ Domain Models found: {len(domain_models)}')
for m in domain_models:
    print(f"    {m['pascal']} ({m['snake']})")

print()

# Test 2: Domain Files
domain_files = agent._get_domain_files(test_idea)
print(f'✓ Domain Files found: {len(domain_files)}')
for f in domain_files:
    print(f"    {f['path']}")
    print(f"      Purpose: {f['purpose'][:60]}...")
    print(f"      Exports: {f.get('exports', [])}")
    print()

print(f'\nExpected: 9 domain models + 6 domain files')
print(f'Actual: {len(domain_models)} models + {len(domain_files)} files')
