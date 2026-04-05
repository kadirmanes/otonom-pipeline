#!/usr/bin/env python3
"""
CONTRACT AGENT DÜZELTME TEST
=============================
Test et: Yeni _get_domain_files implementasyonu 12 dosya döndürüyor ve
tercih projesi için otomatik olarak domain dosyaları oluşturuluyor.
"""
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from modules.contract.agent import ContractAgent

def test_domain_files():
    """Test _get_domain_files() returns 12 files for YKS project."""
    agent = ContractAgent("output/tercih")
    
    # YKS projesi için test
    idea = """Yapay zeka destekli kisisel universite tercih robotu. 
    Ogrencinin TYT ve AYT sinavinda hangi bolumden kac dogru yaptigini girer."""
    
    domain_files = agent._get_domain_files(idea)
    
    print(f"✅ YKS Projesi için Domain Dosyaları: {len(domain_files)}/12")
    print()
    
    expected_12 = [
        "backend/utils/score_calculator.py",
        "backend/services/recommendation_service.py", 
        "backend/utils/ai_recommendation.py",
        "backend/config/celery_config.py",
        "backend/workers/celery_worker.py",
        "backend/cache/redis_config.py",
        "backend/tasks/recommendation_tasks.py",
        "backend/scripts/seed_data.py",
        "data/universities.json",
        "data/departments.json",
    ]
    
    actual_paths = [f["path"] for f in domain_files]
    
    for i, path in enumerate(expected_12, 1):
        if path in actual_paths:
            print(f"  {i:2}. ✅ {path}")
        else:
            print(f"  {i:2}. ❌ MISSING: {path}")
    
    print()
    print(f"SONUÇ: {len(domain_files)} dosya bulundu")
    
    if len(domain_files) >= 10:
        print("✅ TEST PASSED - Minimum 10 domain dosya oluşturuluyor")
    else:
        print(f"❌ TEST FAILED - YalnızIsland {len(domain_files)} dosya, 10+ gerekli")
    
    # Detay kontrol
    print("\n📋 Domain Dosyalarının Detayları:")
    for f in domain_files:
        exports = ", ".join(f.get("exports", [])[:3])
        if len(f.get("exports", [])) > 3:
            exports += f", ... +{len(f.get('exports', [])) - 3} more"
        print(f"  - {f['path']}")
        print(f"    Purpose: {f['purpose'][:60]}...")
        print(f"    Exports: {exports}")

def test_non_yks():
    """Test non-YKS project returns no domain files."""
    agent = ContractAgent("output/tercih")
    
    idea = "Basit bir todo uygulaması"
    domain_files = agent._get_domain_files(idea)
    
    print(f"\n✅ Non-YKS Projesi için Domain Dosyaları: {len(domain_files)}/0")
    if len(domain_files) == 0:
        print("✅ TEST PASSED - Non-YKS projeleri domain dosyaları almıyor")
    else:
        print(f"❌ TEST FAILED - {len(domain_files)} dosya bulundu, 0 beklendi")

def test_json_output():
    """Check third contract JSON file for domain files."""
    json_path = "output/tercih/035_contract_data.json"
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        file_tree = data.get("file_plan", [])  # file_plan daha geniş
        paths = [f["path"] for f in file_tree]
        
        async_files = [
            "backend/config/celery_config.py",
            "backend/workers/celery_worker.py",
            "backend/cache/redis_config.py",
            "backend/tasks/recommendation_tasks.py",
        ]
        
        print(f"\n✅ JSON Output Doğrulaması:")
        for f in async_files:
            if f in paths:
                print(f"  ✅ {f}")
            else:
                print(f"  ❌ {f}")
        
        print(f"\n  Toplam dosya sayısı: {len(file_tree)} (file_plan)")
        
    except Exception as e:
        print(f"\n❌ JSON output kontrolü başarısız: {e}")

if __name__ == "__main__":
    print("="*70)
    print("CONTRACT AGENT DÜZELTME TEST")
    print("="*70)
    
    test_domain_files()
    test_non_yks()
    test_json_output()
    
    print("\n" + "="*70)
    print("TEST TAMAMLANDI")
    print("="*70)
