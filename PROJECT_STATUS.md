# Otonom Pipeline — Proje Durum Dosyası

> **Son Güncelleme**: 2026-04-04
> **Aktif Geliştirme**: Entegrasyon & Stabilizasyon (Tüm fazlar tamamlandı)
> **Durum Kaynağı**: `proje_gelistirme.md` (anayasa) → `PROJECT_STATUS.md` (tek güncellenen)
> **Bu dosyayı her seferinde komple analiz yapmak yerine güncelle.**

---

## Proje Özeti

**Amaç**: Müşteri fikrini → çalışan, test edilmiş uygulamaya dönüştüren otonom AI pipeline'ı.
**Dil**: Python 3.9+, Windows 11 (UTF-8 encoding gerektiriyor: `python -X utf8`)
**LLM Backend**: Google Gemini 2.5-Flash (analiz) + Qwen/Kimi/OpenRouter/Ollama (kod yazımı)

---

## Pipeline Akışı

```
Müşteri Fikri
  ↓
[1] Discovery      → 01_discovery_data.json + 01_discovery_report.md
  ↓
[2] Requirements   → 02_requirements_data.json + 02_requirements_prd.md
  ↓
[3] Architecture   → 03_architecture_data.json + 03_architecture.md
  ↓
[4] Sprint         → 04_sprint_data.json + 04_sprint_plan.md
  ↓
[3.5] Contract     → 035_contract_data.json + 035_contract.md  ← KRİTİK
  ↓
[CW] Code Writer   → app/backend/**  (backend gerçek kod)
  ↓
[TW] Test Writer   → backend/tests/test_*.py + conftest.py
  ↓
[CT] Code Tester   → test sonuçları + fix_history + CT_CONTEXT.md
  ↓
[FW] Frontend Writer → app/frontend/** (openapi.json + CT_CONTEXT.md referanslı) ← YAZILACAK
  ↓
[6] Testing        → 06_test_plan.md
  ↓
[7] Deploy         → Dockerfile + CI-CD + .env.example
```

> ⚠️ `modules/development/agent.py` (Adım 5) — LEGACY / ÖLÜ KOD
> CW+TW+CT üçlüsünden önce yazılmış prototip. "Taslak" kod üretiyor, contract'tan habersiz.
> Pipeline'da artık çağrılmıyor. `_legacy/` altına taşınacak, silinmeyecek (referans için).

> ⚠️ `modules/testing/agent.py` (Adım 6) — LEGACY / TEHLİKELİ
> DevelopmentAgent çıktısını bekliyor (artık o zincir yok). Gerçek kodu okumadan salt LLM ile test taslağı üretiyor.
> TW + CT zaten gerçek test yazıyor ve çalıştırıyor — bu agent onların üzerine yazabilir.
> `_legacy/` altına taşınacak. Kalite metrikleri özeti CT'nin ct_report.md'sine bölüm olarak eklenecek.

---

## Dizin Yapısı

```
otonom-pipeline/
├── core/
│   ├── base_agent.py     # Tüm agent'ların base class'ı
│   ├── gemini.py         # Google Gemini API wrapper (JSON repair, retry)
│   ├── qwen.py           # Çoklu LLM wrapper (Kimi/DashScope/OpenRouter/Ollama)
│   └── tools.py          # Dosya I/O, shell, markdown yardımcıları
│
├── modules/
│   ├── discovery/agent.py      # Adım 1
│   ├── requirements/agent.py   # Adım 2
│   ├── architecture/agent.py   # Adım 3 (YKS domain hard-coded)
│   ├── sprint/agent.py         # Adım 4
│   ├── contract/agent.py       # Adım 3.5 (600+ satır, kritik)
│   ├── code_writer/agent.py    # CW
│   ├── test_writer/agent.py    # TW
│   ├── code_tester/agent.py    # CT ← AKTİF GELİŞTİRME
│   ├── development/agent.py    # Adım 5
│   ├── testing/agent.py        # Adım 6
│   └── deploy/agent.py         # Adım 7
│
├── output/
│   └── tercih/                 # YKS örnek proje çıktısı
│       ├── *.md / *.json       # Pipeline çıktıları
│       └── app/
│           ├── backend/        # FastAPI + SQLAlchemy
│           └── frontend/       # React/Next.js
│
├── pipeline.py                 # Ana orkestratör (511 satır)
├── run_code_pipeline.py        # Legacy runner
├── run_contract_agent.py       # Contract agent test runner
├── test_*.py                   # Unit/integration testler
├── FIX_SUMMARY.md             # Yapılan düzeltmeler
└── PROJECT_STATUS.md          # ← BU DOSYA
```

---

## Bileşen Detayları

### `core/base_agent.py`
- Tüm agent'lar bu class'tan türer
- `think()` → Gemini serbest metin
- `think_json()` → Gemini JSON çıktısı
- `think_local()` → Qwen/Kimi/OpenRouter metin
- `think_json_local()` → Qwen/Kimi JSON çıktısı
- `save_output()`, `save_json()`, `_log()` (renkli)

### `core/gemini.py`
- Model: `gemini-2.5-flash`
- Native JSON mode, sıcaklık kontrolü, konuşma geçmişi
- Bozuk JSON için regex-based repair
- 429 rate limit → exponential backoff

### `core/qwen.py`
- Öncelik sırası: Gemini → Kimi → DashScope → OpenRouter → Ollama
- 300s timeout, hata durumunda fallback zinciri

### `modules/contract/agent.py` — KRİTİK (600+ satır)
**Görevi**: CodeWriter'a bağlayıcı isimlendirme sözleşmesi üretir
**Çıktı**: `contract_data.json` içinde:
- `model_names`: SQLAlchemy ORM class isimleri
- `schema_names`: Pydantic schema isimleri
- `router_modules`: Router modül isimleri
- `class_map`: model → {table, router, schemas}
- `file_tree`: Üretilecek tüm dosyalar

**Garantiler**:
- YKS projesiyse 9 model zorunlu (User, StudentExamResult, UserPreference, City, UserPreferredCity, University, Department, Recommendation, UserFavorite)
- YKS projesiyse 9 domain dosyası zorunlu (score_calculator, recommendation_service, ai_recommendation, celery_config, celery_worker, redis_config, recommendation_tasks, seed_data, data JSONlar)
- LLM bu dosyaları atlarsa fallback + post-generation check devreye girer

### `modules/code_writer/agent.py` — CW
- Contract'tan gelen isimlerle dosyaları tek tek yazar
- Mevcut dosyaları okuyarak import tutarlılığı sağlar
- `fix_file(path, error, current_code)` → CT'den gelen fix isteklerini işler
- Çalışma dizini `backend/` → import'larda `backend.` prefix kullanılmaz

### `modules/test_writer/agent.py` — TW
- Kaynak kodu okuyarak pytest test dosyaları üretir
- `conftest.py` → SQLite in-memory + mock'lar (Redis, Celery, OpenAI)
- Bağımlılıklar dependency injection ile override edilir

### `modules/code_tester/agent.py` — CT
- pytest çalıştırır → hataları **iki kategoriye** ayırır → uygun fixeri çağırır
- MAX_CYCLES = 3, MAX_TEST_FIXES = 4 (döngü başına)
- **Döngü**: `run_tests() → _categorize_failures() → test_fixer | source_fixer → tekrar`
- `ct_report.md` üretir (pass/fail, fix geçmişi, fix türü)

**İki Fix Stratejisi**:
1. **TEST FİXER** (`_fix_test_file`): 422==201, KeyError, yanlış assertion → test dosyasını schemas.py ile uyumlu hale getirir. Routers özeti + schemas.py LLM'ye context olarak verilir.
2. **SOURCE FİXER** (`CW.fix_file`): ImportError, ModuleNotFoundError, OperationalError → kaynak .py dosyasını CodeWriter ile düzeltir.

**`_pre_fix_test_files` yenilikleri**:
- `db` fixture eksikse conftest.py'ye otomatik ekler
- `from backend.xxx import` → `from xxx import` regex düzeltmesi (tüm test dosyaları)

**`_categorize_failures` mantığı**:
- 422 pattern, KeyError, AssertionError → TEST problemi
- ImportError, ModuleNotFoundError, sqlalchemy.exc → SOURCE problemi
- Hataları test dosyasına göre gruplar, en çok hatalı dosya önce düzeltilir

**⚠️ Bilinen Bug — CT Regression Döngüsü**:
`return False` (regression koruması devreye girdiğinde) sonrası aynı test dosyası için aynı prompt LLM'ye tekrar gönderilebilir.
Çözüm: `_failed_attempts: dict[str, list[str]]` → başarısız her denemenin özeti saklanmalı.
Bir sonraki `_fix_test_file` çağrısında prompt'a: *"Bu yaklaşımı denedin ama bozdu: {özet}. Farklı yol bul."* eklenmeli.
Ya da: regression olan dosya o döngü için `_skip_set`'e alınmalı — boşa harcanan token engellenir.

**⚠️ Bilinen Bug — CT Stale Cache**:
`run()` başında `self._schemas_cache` / `self._routers_cache` okunuyor.
Source fixer (`CW.fix_file`) başarılı olunca `schemas.py` veya router değişebilir ama cache eski halini tutar.
Sonraki `_fix_test_file` çağrısı eski schema'yı LLM'ye gönderir → sessiz yanlış cevap, hata bile vermez.
**Çözüm**: `_fix_source_file` başarıyla döndüğünde `self._schemas_cache = None` set et.
`_fix_test_file` girişinde `None` görünce dosyadan yeniden okusun. 2 satır değişiklik.

### `pipeline.py` — Ana Orkestratör
- Interactive mod: proje adı + fikir + adım seçimi
- CLI mod: `python -X utf8 pipeline.py "İsim" "Fikir" "1,2,3,4,35,CW,TW,CT,6,7"`
- Her adımdan sonra onay döngüsü: `e`(onayla) / `y`(tekrar) / `n`(not+tekrar) / `r`(rapor) / `h`(dur)

---

## YKS Domain Desteği

**Otomatik Algılama** (pipeline + architecture + contract'ta):
```python
keywords = ["tyt", "ayt", "yks", "üniversite", "universite", "tercih", "bölüm", "bolum", "puan"]
is_yks = any(k in idea.lower() for k in keywords)
```

**Özel Bileşenler**:
- Puan hesaplama: TYT/AYT net → SAY/EA/SÖZ/DIL puanı + OBP faktörü (0.12 × OBP)
- Hibrit öneri motoru: PostgreSQL filtre + Python sıralama + LLM gerekçesi
- Async: Celery + RabbitMQ
- Cache: Redis
- Master data: 50+ üniversite, 200+ bölüm JSON'ları

---

## Çevre Değişkenleri

```bash
GEMINI_API_KEY=...          # Zorunlu (analiz adımları)
KIMI_API_KEY=...            # Opsiyonel (kod yazımı)
DASHSCOPE_API_KEY=...       # Opsiyonel (kod yazımı)
OPENROUTER_API_KEY=...      # Opsiyonel (kod yazımı)
OLLAMA_URL=http://localhost:11434  # Fallback
QWEN_MODEL=qwen3-coder:latest      # Ollama model
```

---

## Tamamlanan / Bilinen Durumlar

### ✅ Tamamlandı
- 7 adımlı pipeline framework
- Discovery → Requirements → Architecture → Sprint zinciri
- Contract Agent (YKS domain garantileri dahil)
- Code Writer (contract-bağlı, tek-dosya yazımı)
- Test Writer (pytest fixtures + mock'lar)
- Deploy Agent (Docker/CI-CD/monitoring)
- Windows UTF-8 desteği
- JSON repair mekanizması

### 🔧 Son Düzeltmeler (FIX_SUMMARY.md)
- Contract Agent: LLM domain dosyalarını atlıyordu → fallback + post-check ile çözüldü
- Model isimleri tutarsızlığı → `_sanitize_naming()` ile çözüldü
- Import path hatası (`backend.models` yerine `models`) → system prompt güncellendi, CT loop kısmen çözüyor

### 🚧 Aktif Geliştirme
- **CT (Code Tester)**: `modules/code_tester/agent.py`
  - ✅ Test çalıştırma + hata parse
  - ✅ Test-fixer: test dosyalarını schemas.py ile uyumlu hale getirir
  - ✅ Source-fixer: CW aracılığıyla kaynak kod düzeltme
  - ✅ conftest.py `db` fixture otomatik ekleme
  - ✅ Hata kategorize motoru (`_categorize_failures`)
  - ✅ **Bellek cache**: schemas/routers her _fix_test_file çağrısında yeniden okunmuyor (token tasarrufu)
  - ✅ **Regression protection**: fix sonrası otomatik test çalıştır, eski haline göre daha az geçiyorsa geri al
  - ✅ **`ModuleNotFoundError: No module named 'backend'`** → TEST problemi olarak sınıflandır (regex düzeltildi)
  - ✅ **`plate_code`** prompt'ta STR olduğu belirtildi ("06","34" gibi, int değil)
  - ✅ **`"field required"` case sensitivity**: `import backend.xxx` → regex + prompt'a eklendi
  - ✅ **`output/tercih/CT_CONTEXT.md`**: schemas+routers derlenmiş cache dosyası oluşturuldu

### 📋 Yapılacaklar — Öncelik Sırasıyla

#### 🔴 Kritik (ekip mimarisine geçiş)
- [x] **PM Agent** (`orchestration/project_manager.py`) — Quality Gates, human-in-the-loop, escalation, project_log.md
- [x] **Frontend Writer Agent** (`modules/frontend_writer/agent.py`) — React/Next.js, 26 dosya, tam/incremental mod, openapi.json önceliği
- [x] **pipeline.py → PM + FW entegrasyonu** — FW STEP_META'ya eklendi; PM opsiyonel (interactive + `--pm` CLI flag); `_quality_gate`'e FW kontrolü eklendi

#### 🏗️ FAZ Durumları (proje_gelistirme.md)
- [x] **FAZ 1**: State & Artifact Management — `state/project_state.py`, `state/artifact_registry.py`, `runtime/state.json`, `runtime/artifact_registry.json`
- [x] **FAZ 2**: Impact Analyzer — `modules/impact_analyzer/agent.py` — AST (42 direkt) + Registry (60 gecersiz) + LLM semantik + action_plan. `impact_report.json` + `.md` cikti.
- [x] **FAZ 3**: UpdateWriter — `modules/code_writer/update_agent.py` — PATCH(%70 altı, hedef blok yamalama) / REWRITE(PM onaylı) karar motoru. AST ile hedef blok tespiti, import enjeksiyonu, syntax check + rollback, yedek sistemi. models.py `User` sınıfı %29 → PATCH modu doğrulandı.
- [x] **FAZ 4**: CT Memory — `modules/code_tester/memory.py` + `agent.py` entegrasyonu. `fail_log.json` kalıcı kayıt, hata parmak izi (fingerprint), unsolvable bayrağı (3 deneme), prompt injection, global kısıtlar (5 builtin), CT agent `_fix_test_file` + source_fix bloğuna 0 satır run() değişikliği olmadan eklendi.
- [x] **FAZ 5**: PM Agent — `orchestration/project_manager.py`. RequestClassifier (heuristik+LLM), Greenfield→pipeline.run_pipeline() sarmalama, Update→ImpactAnalyzer+UpdateWriter+CT akışı, Quality Gates (CW hash/CT test/TW dosya), Human-in-the-Loop (50+ dosya eşiği), Escalation mekanizması, `project_log.md` izlenebilirlik.

#### 🟡 Önemli
- [ ] DB migration dosyaları (Alembic)
- [ ] Gemini rate limit iyileştirmesi
- [ ] Test coverage raporlama
- [ ] Uçtan uca tam entegrasyon testi (tüm adımlar)
- [ ] Local Ollama fallback testi

#### 🟡 Frontend Tester Agent — Tasarım (FW sonrası gelecek adım)
Pipeline sırası şöyle olmalı:
```
FW (frontend yaz) → FT (frontend test) → Deploy
```
**FT Agent yapacakları:**
- `npm run build` → derleme hatası varsa FW'ye geri gönder (fix_file benzeri)
- `eslint` → tip/lint hataları düzelt
- İleride: Jest/Playwright ile component/e2e testleri

**Neden önemli**: FW şu an `index.css` gibi dosyaları atlıyor, import hataları üretiyor. FT olmadan bu hatalar ancak manuel fark ediliyor. FT agent build çıktısını parse edip FW'ye fix görevi verebilir — CT'nin backend'e yaptığının aynısı.

- [ ] `modules/frontend_tester/agent.py` yazılacak (CT mimarisinin frontend versiyonu)
- [ ] `pipeline.py`'e "FT" adımı eklenecek (FW'den sonra)

#### 🔴 FrontendWriter — Bilinen Bug: Eksik Zorunlu Dosyalar
LLM dosya listesini planlarken `index.css`, `tsconfig.node.json`, `postcss.config.js` gibi zorunlu altyapı dosyalarını atlıyor.
Agent sadece kendi ürettiği listeyi yazıyor — listede yoksa yazmıyor.
**Çözüm**: `FrontendWriterAgent`'ın planlama prompt'una sabit bir "her zaman eklenecek dosyalar" listesi eklenmeli:
```python
REQUIRED_FILES = [
    "src/index.css",          # Tailwind directives
    "tsconfig.node.json",     # Vite için zorunlu
    "postcss.config.js",      # Tailwind için zorunlu
]
# Planlama sonrası: bu dosyalar listede yoksa otomatik ekle
```

#### 🔧 Teknik Borç
- [x] **CT Bug #1 — Regression Döngüsü**: `_failed_attempts` dict + `_skip_test_files` set eklendi
- [x] **CT Bug #2 — Stale Cache**: source fix sonrası schemas/router cache `None` yapılıyor
- [x] **`modules/development/agent.py`**: `_legacy/` klasörüne taşındı
- [x] **`modules/testing/agent.py`**: `_legacy/` klasörüne taşındı
- [x] **Streamlit UI** (`ui.py`): pipeline.py'ye `log_fn/approval_fn/note_fn` callback'leri eklendi
- [ ] **Ollama context limiti**: Contract agent + CT büyük prompt'lar gönderiyor. Ollama fallback devreye girdiğinde chunking/kısaltma mantığı yok — büyük context'te sessizce fail edebilir
- [ ] **Incremental feature geliştirme**: Sistem şu an sadece greenfield. Mevcut `app/` dizininde kod varken yeni özellik ekleme stratejisi yok. CW'nin `fix_file` mantığına benzer bir "update_file(path, feature_desc)" metodu gerekiyor

---

## Çalıştırma

```bash
# Interactive
python -X utf8 pipeline.py

# CLI - tam pipeline
python -X utf8 pipeline.py "Üniversite Tercih" "YKS puanından öneri veren AI" "1,2,3,4,35,CW,TW,CT,6,7"

# CLI - sadece CT kısmı (önceki adım çıktıları zaten var)
python -X utf8 pipeline.py "tercih" "" "CT" --auto

# Contract agent test
python -X utf8 run_contract_agent.py
```

---

---

## Hedef Ekip Mimarisi (Gerçek Yazılım Ekibi Yapısı)

Kullanıcının hedefi: Her rolün gerçek bir AI agent'a karşılık geldiği otonom yazılım ekibi.

```
                    ┌──────────────────────────┐
                    │      PM Agent            │  ← YENİ
                    │  modules/project_manager │
                    │  • Görevi ekibe atar     │
                    │  • Her adımı değerlendirir│
                    │  • devam/tekrar/dur karar│
                    │  • project_log.json tutar│
                    └────────────┬─────────────┘
                                 │ orchestrate
       ┌─────────────────────────┼──────────────────────┐
       ▼                         ▼                      ▼
┌──────────────┐    ┌─────────────────────┐   ┌──────────────────┐
│ Backend Dev  │    │  Frontend Dev        │   │   Tester         │
│ CodeWriter   │    │  FrontendWriter      │   │  TW + CT         │
│ CW ✅ Var   │    │  ❌ YENİ YAZILACAK  │   │  ✅ Var          │
└──────────────┘    └─────────────────────┘   └──────────────────┘
       ┌─────────────────────────┐
       │     DevOps              │
       │     Deploy Agent        │
       │     ✅ Var              │
       └─────────────────────────┘
```

### PM Agent — Tasarım Notları
- **Giriş**: Her adımın çıktı dict'i + kullanıcı onayı
- **Çıktı**: `devam` / `tekrar` / `dur` kararı + `proje_log.json`
- **Şu an `pipeline.py` ne yapıyor**: Sadece sıralı çağrı + terminal onayı (`e/y/n/r/h`)
- **PM Agent ne yapacak**: LLM ile adım çıktısını değerlendirecek, kalite skoru üretecek, sonraki adıma geçip geçmeyeceğine karar verecek
- **`pipeline.py` rolü**: PM Agent devreye girince sadece başlatıcı/CLI katmanı kalacak

**Human-in-the-loop kriterleri** (PM Agent durdurup insan müdahalesi beklediği durumlar):
- CT `MAX_CYCLES` aşıldı, hala başarısız testler var
- Aynı kaynak dosya 3+ kez fix edildi ama hata devam ediyor
- Backend openapi.json üretilemedi (FW başlatılmamalı)
- Kritik model değişikliği: CT source fix'i modellerde kolon ekleyip sildi
- Deploy adımı: production environment değişkenleri eksik

**Durum Yönetimi Tasarımı**:
- `proje_log.json`: `{adım, durum, timestamp, karar, notlar}` listesi
- Her adım başında PM log'dan önceki başarısız denemeleri okur
- Pipeline belli bir adımdan devam ettirilebilmeli (restart mekanizması)
- Backend fail → FrontendWriter bekletilir, döngüye sokulmamalı

### Frontend Writer Agent — Tasarım Notları
- **Çıktı**: `app/frontend/` altında gerçek React/Next.js dosyaları
- **Çalışma mantığı**: CW ile aynı felsefe — bir seferde tek dosya
- **YKS özel sayfalar**: giriş, puan hesaplama formu, öneri listesi, favori üniversiteler
- **API entegrasyonu**: `src/hooks/useApi.js` → backend endpoint'leriyle uyumlu fetch hook'ları
- **Şu an ne var**: CW `app/frontend/src/App.jsx` + birkaç sayfa şablonu yazıyor ama gerçek API bağlantısı yok

**⚠️ Stale Contract Problemi — Giriş kaynağı öncelik sırası**:
CT source fix yaptığında `schemas.py` değişebilir → `contract_data.json` eskir → frontend/backend uyuşmaz.
FrontendWriter referans sırası:
```
1. app/backend/openapi.json   ← FastAPI'nin ürettiği güncel spec (en güvenilir)
2. output/<proje>/CT_CONTEXT.md  ← CT'nin derlediği schemas+routers özeti
3. 035_contract_data.json     ← Son çare, sadece naming/model isimleri için
```
`openapi.json` üretmek için: backend ayağa kaldırılıp `/openapi.json` endpoint'i dump edilmeli VEYA CT sonrası `fastapi.openapi()` çağrılmalı.

---

## Agent Arayüz Özeti (Hızlı Başvuru)

| Agent | Sınıf | Dosya | Giriş | Çıktı |
|---|---|---|---|---|
| BaseAgent | `BaseAgent` | `core/base_agent.py` | — | `think()`, `think_json()`, `think_local()`, `think_json_local()`, `save_output()`, `save_json()` |
| Discovery | `DiscoveryAgent` | `modules/discovery/agent.py` | `{idea, project_name}` | `01_discovery_data.json` + `.md` |
| Requirements | `RequirementsAgent` | `modules/requirements/agent.py` | discovery çıktısı | `02_requirements_data.json` + PRD |
| Architecture | `ArchitectureAgent` | `modules/architecture/agent.py` | requirements çıktısı | `03_architecture_data.json` + `.md` |
| Sprint | `SprintAgent` | `modules/sprint/agent.py` | architecture çıktısı | `04_sprint_data.json` + plan |
| Contract | `ContractAgent` | `modules/contract/agent.py` | sprint çıktısı | `035_contract_data.json` (600+ satır, KRİTİK) |
| CodeWriter | `CodeWriterAgent` | `modules/code_writer/agent.py` | contract çıktısı | `app/backend/**` dosyaları |
| TestWriter | `TestWriterAgent` | `modules/test_writer/agent.py` | CW çıktısı | `backend/tests/test_*.py` + conftest.py |
| CodeTester | `CodeTesterAgent` | `modules/code_tester/agent.py` | TW çıktısı | `ct_report.md`, fix_history |
| Deploy | `DeployAgent` | `modules/deploy/agent.py` | testing çıktısı | Dockerfile, CI-CD, .env.example |
| **PM** | `ProjectManagerAgent` | `modules/project_manager/agent.py` | ✅ İskelet hazır | `project_log.json`, kalite skoru, human-in-the-loop |
| **FrontendWriter** | `FrontendWriterAgent` | `modules/frontend_writer/agent.py` | CT çıktısı (openapi.json > CT_CONTEXT.md > contract_data.json) | `app/frontend/**`, `fw_report.md` |

### CodeWriter — Kritik Detaylar
- `fix_file(path, error, current_code)` metodu var → CT'den çağrılır
- Çalışma dizini `backend/` — import'larda `backend.` prefix **kullanılmaz**
- `SYSTEM_PROMPT` içinde import kuralları var (ilk 50 satır), dosya sonu `## END_OF_FILE ##`

### TestWriter — Kritik Detaylar
- `conftest.py` → SQLite in-memory + mock'lar (Redis, Celery, OpenAI)
- `app.dependency_overrides` ile `get_db` → SQLite'a yönlendirilir
- Dosya sonu `## END_OF_FILE ##`

### CodeTester — Kritik Detaylar
- `MAX_CYCLES = 3`, `MAX_TEST_FIXES = 4`
- `_schemas_cache`, `_routers_cache`, `_conftest_cache` → run() başında 1 kez okunur
- `_pre_fix_test_files()` → `from backend.xxx import` → `from xxx import` regex düzeltmesi
- Regression protection: fix öncesi/sonrası test sayısı karşılaştırılır, düşerse geri alınır
- `output/<proje>/CT_CONTEXT.md` → schemas+routers derlenmiş özet

---

## Güncelleme Notları

| Tarih | Güncellenen | Not |
|-------|------------|-----|
| 2026-04-04 | FrontendWriter — Bilinen Bug | LLM planlama adımında `index.css`, `tsconfig.node.json`, `postcss.config.js` atlanıyor. Agent listede olmayan dosyayı yazmıyor. Düzeltme: `REQUIRED_FILES` sabit listesi + planlama sonrası otomatik ekleme. |
| 2026-04-04 | Streamlit UI threading fix | `_run_pipeline_thread` artık `st.session_state` yerine Queue'ları doğrudan arg olarak alıyor. Arka plan thread'den session_state erişimi güvensiz — modül-level global'lar da Streamlit rerun'da sıfırlanıyor. |
| 2026-04-04 | `gemini-2.0-flash` deprecated | `core/qwen.py` L30: `GEMINI_MODEL` default `gemini-2.5-flash` yapıldı. Eski model 404 döndürüyordu. |
| 2026-04-04 | FW sleep 6→2s | `modules/frontend_writer/agent.py`: 26 dosya × (10-20s LLM + 6s sleep) ≈ 9 dk → timeout. Sleep 2s'ye indirildi. |
| 2026-04-04 | FW + PM pipeline entegrasyonu | `FrontendWriterAgent` STEP_META'ya eklendi ("FW" adımı); `pipeline.py` interactive modda PM sorusu + `--pm` CLI flag; `_run_greenfield` + `_quality_gate`'e FW desteği eklendi; `_override_steps` ile dış adım listesi kabul ediliyor. |
| 2026-04-04 | FAZ 5 tamamlandı | `orchestration/project_manager.py`: RequestClassifier (6/6 test OK), Quality Gates (CW/CT/TW), Human-in-the-loop (50+ dosya eşiği), Escalation→project_log.md, Greenfield/Update çift akış, pipeline.py'ye dokunulmadı. |
| 2026-04-03 | FAZ 4 tamamlandı | `modules/code_tester/memory.py`: CTMemory, FailRecord, FixConstraint, fingerprint, pattern tespiti, global_patterns, build_memory_aware_prompt. `agent.py`'e 6 noktada entegrasyon (run() mantığı değişmedi). 3 deneme → unsolvable doğrulandı. |
| 2026-04-03 | FAZ 3 tamamlandı | `modules/code_writer/update_agent.py`: PatchTarget(AST), impact_ratio, PATCH/REWRITE karar ağacı, import enjeksiyonu, syntax rollback, backup sistemi (`runtime/update_backups/`). |
| 2026-04-03 | FAZ 2 tamamlandı | `modules/impact_analyzer/agent.py`: ASTScanner (import ters graf), ImpactAnalyzerAgent.run(), LLM semantik analizi, action_plan (SOURCE→DERIVED→TEST sırası), `impact_report.json`+`.md`. models.py değişince 42 direkt / 60 gecersiz artifact doğrulandı. |
| 2026-04-03 | FAZ 1 tamamlandı (tam) | `state/artifact_registry.py` eklendi: 277 dosya sınıflandırıldı (SOURCE/DERIVED/TEST/DOC/CONFIG/PIPELINE), statik bağımlılık haritası, `is_valid()`, `invalidate_dependents()` (schemas.py → 54 dosya zinciri). `runtime/artifact_registry.json` üretildi. |
| 2026-04-03 | FAZ 1 tamamlandı (kısım 1) | `state/project_state.py` + `state/__init__.py` yazıldı; `runtime/state.json` (275 dosya hash) ve `runtime/snapshots/baseline_*.json` oluşturuldu. `ProjectState`: scan/save/snapshot/diff/has_changed_since API'si. pipeline.py'ye dokunulmadı. |
| 2026-04-03 | İlk oluşturma | Komple proje analizi |
| 2026-04-03 | CT agent yeniden yazıldı | Test-fixer + source-fixer çift strateji, db fixture ekleme |
| 2026-04-03 | CT agent — 5 kritik fix | Bellek cache + regression protection + backend import fix + plate_code str + case sensitivity |
| 2026-04-03 | output/tercih/CT_CONTEXT.md | Schemas+routers derlenmiş cache dosyası oluşturuldu (token tasarrufu) |
| 2026-04-03 | PROJECT_STATUS.md | Ekip mimarisi, agent arayüz özeti, PM+FrontendWriter tasarım notları eklendi |
| 2026-04-03 | PROJECT_STATUS.md | Mantık hataları ve teknik borç eklendi: CT regression bug, stale contract, Adım5 legacy, Ollama limit, incremental feature eksikliği |
| 2026-04-03 | PROJECT_STATUS.md | CT Stale Cache bug eklendi; Adım6 (testing/agent.py) legacy statüsüne alındı |
| 2026-04-03 | Çoklu dosya | CT Bug #1+#2 düzeltildi; legacy temizlendi; PM Agent yazıldı; Streamlit UI eklendi |

---

## CT Agent — Token Tasarrufu Mekanizması

Sorun: Her `_fix_test_file()` çağrısında schemas.py (~4000 char) + routers (~2000 char) tekrar okunuyordu.
5 test dosyası düzeltilirken = 5 × 6000 = 30.000 char ekstra I/O + LLM context.

Çözüm:
- `run()` başında tek seferlik oku → `self._schemas_cache`, `self._routers_cache`, `self._conftest_cache`
- `_fix_test_file()` `getattr(self, '_schemas_cache', None)` ile cache'ten al
- `output/<proje>/CT_CONTEXT.md`: Elle derlenmiş özet. CT fix prompt'larında bu kullanılabilir.

## CT Agent — Regression Protection

Sorun: Test fixer tüm dosyayı yeniden yazıyordu → daha önce geçen testler bozuluyordu.
Örnek: 83 geçen → 44 geçen (2. CT çalıştırmasında)

Çözüm:
1. Düzeltmeden önce `_count_file_passed(backend_dir, test_path)` → baseline_pass
2. Düzeltme sonrası tekrar çalıştır → new_pass
3. `new_pass < baseline_pass` ise backup'tan geri yükle, `return False`
4. Bu sayede hiçbir fix toplam geçen test sayısını düşüremez
