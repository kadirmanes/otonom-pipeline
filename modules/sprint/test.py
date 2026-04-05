"""
Adım 4: Sprint Agent Testi
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.tools import read_json
from modules.sprint.agent import SprintAgent

DATA_FILE = "output/yerel-esnaf-siparis-uygulamasi/03_architecture_data.json"

if __name__ == "__main__":
    print("=" * 60)
    print("  ADIM 4 TEST: Sprint Planlama Agent")
    print("=" * 60)

    if not os.path.exists(DATA_FILE):
        print(f"HATA: {DATA_FILE} bulunamadı!")
        print("Önce architecture/test.py çalıştırın.")
        sys.exit(1)

    arch_data = read_json(DATA_FILE)
    print(f"\nProje: {arch_data.get('project_name')}")
    print(f"API endpoint'leri: {len(arch_data.get('api_endpoints', []))} adet")

    project_dir = f"output/{arch_data.get('project_name', 'proje').lower().replace(' ', '-')}"
    agent = SprintAgent(project_dir=project_dir)
    result = agent.run(arch_data)

    print("\n" + "=" * 60)
    print("  SONUÇ")
    print("=" * 60)
    print(f"  Ekip rolleri: {len(result.get('team_roles', []))} adet")
    print(f"  Sprint sayısı: {len(result.get('sprints', []))} adet")
    print(f"  Toplam story points: {result.get('total_story_points', 0)}")
    print(f"  Sprint raporu: {result.get('report_path')}")
    print("\nTest BAŞARILI!")
