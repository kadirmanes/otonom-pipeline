"""
Adım 2: Requirements Agent Testi
Önceki discovery çıktısını kullanır.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.tools import read_json
from modules.requirements.agent import RequirementsAgent

# Discovery çıktısını yükle
DATA_FILE = "output/yerel-esnaf-siparis-uygulamasi/01_discovery_data.json"

if __name__ == "__main__":
    print("=" * 60)
    print("  ADIM 2 TEST: Gereksinim & PRD Agent")
    print("=" * 60)

    # Discovery verisini oku
    if not os.path.exists(DATA_FILE):
        print(f"HATA: {DATA_FILE} bulunamadı!")
        print("Önce discovery/test.py çalıştırın.")
        sys.exit(1)

    discovery_data = read_json(DATA_FILE)
    print(f"\nProje: {discovery_data.get('project_name')}")
    print(f"Sorun: {discovery_data.get('problem_statement', '')[:100]}...")

    # Agent çalıştır
    project_dir = f"output/{discovery_data.get('project_name', 'proje').lower().replace(' ', '-')}"
    agent = RequirementsAgent(project_dir=project_dir)

    result = agent.run(discovery_data)

    print("\n" + "=" * 60)
    print("  SONUÇ")
    print("=" * 60)
    print(f"  Kullanıcı hikayeleri: {len(result.get('user_stories', []))} adet")
    print(f"  Fonksiyonel gereksinimler: {len(result.get('functional_requirements', []))} adet")
    print(f"  Fonksiyonel olmayan: {len(result.get('non_functional_requirements', []))} adet")
    print(f"  MVP özellikleri: {len(result.get('mvp_scope', {}).get('mvp_features', []))} adet")
    print(f"  PRD raporu: {result.get('report_path')}")
    print("\nTest BAŞARILI!")
