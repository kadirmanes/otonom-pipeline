#!/usr/bin/env python3
"""
CONTRACT AGENT RUNNER - tercih Projesi
=======================================
03_architecture_data.json'u al, Contract Agent'ı çalıştır, raporları güncelle
"""
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from modules.contract.agent import ContractAgent

def main():
    project_dir = "output/tercih"
    
    # Önce input dosyasını kontrol et
    arch_data_path = os.path.join(project_dir, "03_architecture_data.json")
    
    if not os.path.exists(arch_data_path):
        print(f"❌ Dosya bulunamadı: {arch_data_path}")
        return
    
    print("="*70)
    print("CONTRACT AGENT - tercih PROJESİ")
    print("="*70)
    print(f"\n📂 Input: {arch_data_path}")
    
    # Input verisini oku
    with open(arch_data_path, 'r', encoding='utf-8') as f:
        input_data = json.load(f)
    
    # Contract Agent'ı çalıştır
    print("\n🚀 Contract Agent çalıştırılıyor...\n")
    
    agent = ContractAgent(project_dir)
    result = agent.run(input_data)
    
    print("\n" + "="*70)
    print("✅ TAMAMLANDI")
    print("="*70)
    print(f"\nÖüktüler:")
    print(f"  📄 Report: {result.get('report_path', 'N/A')}")
    print(f"  📊 Models: {len(result.get('contract', {}).get('model_names', []))}")
    print(f"  📁 Dosya Sayısı: {len(result.get('file_plan', []))}")
    
    # file_plan'da domene dosyaları kontrol et
    file_plan = result.get('file_plan', [])
    domain_keywords = ['celery', 'redis', 'score_calculator', 'recommendation', 'seed_data', 'universities', 'departments']
    
    print(f"\n🔍 Domain Dosyaları Kontrolü:")
    domain_count = 0
    for f in file_plan:
        path = f.get('path', '')
        for kw in domain_keywords:
            if kw in path.lower():
                print(f"  ✅ {path}")
                domain_count += 1
                break
    
    if domain_count >= 8:
        print(f"\n✅ SUCCESS - {domain_count} domain dosyası bulundu (8+ gerekli)")
    else:
        print(f"\n⚠️  WARNING - {domain_count} domain dosyası bulundu (8+ gerekli)")

if __name__ == "__main__":
    main()
