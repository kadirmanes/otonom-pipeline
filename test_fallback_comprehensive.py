#!/usr/bin/env python3
"""
FALLBACK TEST - LLM olmadan
============================
_fallback_file_tree() metodunun tümü 10+ domain dosya + models döndürüp döndürmediğini test et.
"""
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from modules.contract.agent import ContractAgent

def test_fallback():
    agent = ContractAgent("output/tercih")
    
    # Naming örneği
    naming = {
        "model_names": [
            "User", "StudentExamResult", "UserPreference", "City", 
            "UserPreferredCity", "University", "Department", "Recommendation", "UserFavorite"
        ],
        "schema_names": [
            "UserCreate", "UserResponse", "UserUpdate",
            "StudentExamResultCreate", "StudentExamResultResponse",
            "UniversityCreate", "UniversityResponse",
            "DepartmentCreate", "DepartmentResponse",
        ] + ["SomeSchema"] * 12,  # Total 25+
        "router_modules": ["users", "student_exam_results", "preferences", "cities", "universities", "departments", "recommendations", "favorites"]
    }
    
    idea = "Yapay zeka destekli kisisel universite tercih robotu. Ogrencinin TYT ve AYT sinavinda hangi bolumden kac dogru yaptigini girer."
    
    print("="*80)
    print("FALLBACK TEST - TÜM DOMAİN DOSYALARI VE MODELLER GARANTILI Mİ?")
    print("="*80)
    
    # Fallback çalıştır
    files = agent._fallback_file_tree("fastapi", "react", naming, idea)
    
    print(f"\n✅ Toplam Dosya: {len(files)}")
    
    # Kontrol listesi
    checks = {
        "Models (9)": [],
        "Domain FR (3)": [
            "backend/utils/score_calculator.py",
            "backend/services/recommendation_service.py",
            "backend/utils/ai_recommendation.py",
        ],
        "Async Celery (2)": [
            "backend/config/celery_config.py",
            "backend/workers/celery_worker.py",
        ],
        "Async Redis (2)": [
            "backend/cache/redis_config.py",
            "backend/tasks/recommendation_tasks.py",
        ],
        "Data Files (3)": [
            "backend/scripts/seed_data.py",
            "data/universities.json",
            "data/departments.json",
        ],
        "Core Backend (6)": [
            "backend/config.py",
            "backend/database.py",
            "backend/models.py",
            "backend/schemas.py",
            "backend/crud.py",
            "backend/auth.py",
        ],
    }
    
    # File paths set
    file_paths = {f["path"] for f in files}
    
    # Models kontrolü
    for f in files:
        if f["path"] == "backend/models.py":
            exports = f.get("exports", [])
            checks["Models (9)"] = exports
            print(f"\n📦 backend/models.py exports ({len(exports)}):")
            for m in exports:
                print(f"    ✅ {m}")
            if len(exports) == 9:
                print(f"    ✓ PERFECT - 9 modeli Hepsi!")
            else:
                print(f"    ✗ WARNING - {len(exports)}/9 model ({', '.join(exports)})")
            break
    
    # Domain dosyaları kontrol
    print(f"\n📋 Domain Dosyaları Kontrol:")
    domain_found = 0
    for category, files_list in list(checks.items())[1:]:
        if isinstance(files_list, list):
            print(f"\n  {category}:")
            for file_path in files_list:
                if file_path in file_paths:
                    print(f"    ✅ {file_path}")
                    domain_found += 1
                else:
                    print(f"    ❌ MISSING: {file_path}")
    
    # Sonuç
    print(f"\n" + "="*80)
    print(f"SONUÇ: {domain_found}/{sum(len(v) for v in checks.values() if isinstance(v, list))} domain dosyası bulundu")
    
    if domain_found >= 10:
        print("✅ SUCCESS - Fallback tam ve garantili")
    else:
        print(f"❌ FAILED - {domain_found} dosya, 10+ gerekli")
    
    print("="*80)

if __name__ == "__main__":
    test_fallback()
