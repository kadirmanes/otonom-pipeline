"""
Adım 7: Deploy Agent Testi
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.tools import read_json
from modules.deploy.agent import DeployAgent

DATA_FILE = "output/yerel-esnaf-siparis-uygulamasi/06_testing_data.json"

if __name__ == "__main__":
    print("=" * 60)
    print("  ADIM 7 TEST: Yayınlama Agent")
    print("=" * 60)

    if not os.path.exists(DATA_FILE):
        print(f"HATA: {DATA_FILE} bulunamadı!")
        print("Önce testing/test.py çalıştırın.")
        sys.exit(1)

    testing_data = read_json(DATA_FILE)

    # Önceki adımlardan ek veri al
    for step_file, keys in [
        ("03_architecture_data.json", ["api_endpoints", "system_layers", "database_schema"]),
        ("04_sprint_data.json", ["sprints", "team_roles"]),
        ("05_development_data.json", ["code_files"]),
    ]:
        path = f"output/yerel-esnaf-siparis-uygulamasi/{step_file}"
        if os.path.exists(path):
            data = read_json(path)
            for key in keys:
                if key not in testing_data and key in data:
                    testing_data[key] = data[key]

    print(f"\nProje: {testing_data.get('project_name')}")
    print(f"Test senaryoları: {len(testing_data.get('test_scenarios', []))}")

    project_dir = f"output/{testing_data.get('project_name', 'proje').lower().replace(' ', '-')}"
    agent = DeployAgent(project_dir=project_dir)
    result = agent.run(testing_data)

    print("\n" + "=" * 60)
    print("  SONUÇ")
    print("=" * 60)
    print(f"  Deploy dosyaları: {len(result.get('deploy_files', []))} adet")
    for f in result.get("deploy_files", []):
        print(f"    {f.get('path','')}")
    print(f"  Final rapor: {result.get('report_path')}")
    print("\n  PIPELINE TAMAMLANDI! (7/7)")
