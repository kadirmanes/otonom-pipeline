"""
Adım 3: Architecture Agent Testi
Önceki requirements çıktısını kullanır.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.tools import read_json
from modules.architecture.agent import ArchitectureAgent

DATA_FILE = "output/yerel-esnaf-siparis-uygulamasi/02_requirements_data.json"

if __name__ == "__main__":
    print("=" * 60)
    print("  ADIM 3 TEST: Mimari Tasarım Agent")
    print("=" * 60)

    if not os.path.exists(DATA_FILE):
        print(f"HATA: {DATA_FILE} bulunamadı!")
        print("Önce requirements/test.py çalıştırın.")
        sys.exit(1)

    requirements_data = read_json(DATA_FILE)
    print(f"\nProje: {requirements_data.get('project_name')}")
    print(f"Fonksiyonel gereksinimler: {len(requirements_data.get('functional_requirements', []))} adet")

    project_dir = f"output/{requirements_data.get('project_name', 'proje').lower().replace(' ', '-')}"
    agent = ArchitectureAgent(project_dir=project_dir)

    result = agent.run(requirements_data)

    print("\n" + "=" * 60)
    print("  SONUÇ")
    print("=" * 60)
    print(f"  Teknoloji katmanları: {len(result.get('tech_stack', {}))} adet")
    print(f"  Sistem katmanları: {len(result.get('system_layers', []))} adet")
    print(f"  DB tabloları: {len(result.get('database_schema', {}).get('tables', []))} adet")
    print(f"  API endpoint'leri: {len(result.get('api_endpoints', []))} adet")
    print(f"  Mimari raporu: {result.get('report_path')}")
    print("\nTest BAŞARILI!")
