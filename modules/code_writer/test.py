"""
CodeWriter + TestWriter + CodeTester — birleşik test
Architecture datasından başlar, kodu yazar, test eder.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.tools import read_json
from modules.code_writer.agent import CodeWriterAgent
from modules.test_writer.agent import TestWriterAgent
from modules.code_tester.agent import CodeTesterAgent

ARCH_FILE = "output/yerel-esnaf-siparis-uygulamasi/03_architecture_data.json"
REQ_FILE  = "output/yerel-esnaf-siparis-uygulamasi/02_requirements_data.json"

if __name__ == "__main__":
    print("=" * 60)
    print("  KOD YAZMA + TEST DÖNGÜSÜ")
    print("=" * 60)

    for f in [ARCH_FILE, REQ_FILE]:
        if not os.path.exists(f):
            print(f"HATA: {f} bulunamadı!")
            sys.exit(1)

    data = read_json(ARCH_FILE)
    req  = read_json(REQ_FILE)
    data["functional_requirements"] = req.get("functional_requirements", [])
    data["mvp_scope"]               = req.get("mvp_scope", {})

    project_dir = f"output/{data.get('project_name','proje').lower().replace(' ','-')}"

    # ── 1. Kod Yaz ───────────────────────────────────────────────────────────
    print("\n[1/3] Kod yazılıyor...")
    cw = CodeWriterAgent(project_dir=project_dir)
    cw_result = cw.run(data)
    print(f"  ✓ {len(cw_result.get('written_files',[]))} dosya yazıldı")
    print(f"  ✗ {len(cw_result.get('failed_files',[]))} başarısız")

    # ── 2. Test Yaz ──────────────────────────────────────────────────────────
    print("\n[2/3] Test dosyaları yazılıyor...")
    tw = TestWriterAgent(project_dir=project_dir)
    tw_result = tw.run(cw_result)
    print(f"  ✓ {len(tw_result.get('test_files',[]))} test dosyası")
    print(f"  ✓ {len(tw_result.get('test_scenarios',[]))} senaryo")

    # ── 3. Test Çalıştır ─────────────────────────────────────────────────────
    print("\n[3/3] Testler çalıştırılıyor (max 3 düzeltme döngüsü)...")
    ct = CodeTesterAgent(project_dir=project_dir)
    ct_result = ct.run(tw_result)

    print("\n" + "=" * 60)
    print("  SONUÇ")
    print("=" * 60)
    print(f"  Durum     : {ct_result.get('final_status','?').upper()}")
    print(f"  Geçen     : {ct_result.get('total_passed',0)}")
    print(f"  Başarısız : {ct_result.get('total_failed',0)}")
    print(f"  Düzeltme  : {len(ct_result.get('fix_history',[]))} döngü")
    print(f"  Rapor     : {ct_result.get('report_path','')}")
    print(f"  App dizin : {ct_result.get('app_dir','')}")
