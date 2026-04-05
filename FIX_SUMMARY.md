# Contract Agent - Domain Dosyaları Fix'i

## Sorunlar (Tespit Edilen)

1. **`_generate_file_tree()` - LLM Atlaması**: domain dosyaları prompt'a yazılmasına rağmen LLM çoğu zaman çıktıdan atladı
   - YKS modelleri: Kullanici, SinavSonucu, TercihKriteri, Universite, Bolum, Oneri, Sehir, Fakulte, Favori (9 model)
   - Kritik dosyalar: score_calculator.py, recommendation_service.py, ai_recommendation.py, seed_data.py, universities.json, departments.json

2. **`_fallback_file_tree()` - Eksik Fallback**: domain dosyaları fallback'in sonuna ekleniyor, fallback başarılı olmazsa sorun yok, ama LLM başarılı olup domain dosyalarını atlarsa sorun

3. **`_generate_naming()` - Model Sayısı Kontrolü Yok**: LLM 4 model döndürebiliyor, eksik modeller sessiz kalabiliyor

## Çözümler (Uygulanmış)

### ✅ Adım 1: Fallback'e Domain Dosyaları BAŞTA Ekleme
```python
# _fallback_file_tree() başında
files = []
domain_files = self._get_domain_files(idea)  # YKS'ye özgü 6 dosya
files.extend(domain_files)                    # MUTLAKA ilk sıraya ekle
files.extend([...])                           # Sonra generic dosyalar
```
**Etki**: Fallback çalışsa da domain dosyaları garanti olur

### ✅ Adım 2: LLM Prompt'unu Güçlendirme
```python
# _generate_file_tree()'de prompt tekrar yazıldı:
UYARI: "Eğer YKS/Üniversite Tercih projesi ise, aşağıdaki domain dosyalarını MUTLAKA ekle:"
# + domain dosyalarının açık listesi
# + "KRITIK: domain dosyalarını ATLA!" uyarısı
```
**Etki**: LLM'nin domain dosyaları atlaması neredeyse imkansız

### ✅ Adım 3: Eksik Domain Dosyaları Kontrol ve Ekleme
```python
# _generate_file_tree() sonunda:
if domain_files:
    existing_paths = {f.get("path", "") for f in files}
    missing_domain = []
    for df in domain_files:
        if df["path"] not in existing_paths:
            missing_domain.append(df)
            files.append(df)
    if missing_domain:
        log("UYARI: N domain dosyası LLM'nin atlattı, manuellen eklendi!")
```
**Etki**: LLM atlarsa bile dosyalar yine önlenmiş katmanla ekleniyor + warning log

### ✅ Adım 4: Model Sayısı Kontrolü Loglama
```python
# _generate_naming() YKS bölümünde:
before_count = len(result["model_names"])
# ... domain modelleri ekle ...
after_count = len(result["model_names"])
if after_count > before_count:
    log(f"YKS modelleri: LLM {before_count} model verdi, {after_count - before_count} eklendi")
```
**Etki**: LLM atlaması görünür hale geliyor (debug/audit trail)

## Beklenen Sonuç

YKS projesinde artık garantili:
✅ 9 model (4 generic + 5 ek domain)
✅ 6 domain dosyası (score_calculator.py, recommendation_service.py, vb.)
✅ 27+ schema (her model için Create, Update, Response)
✅ Logging: eksikler açıkça kaydediliyor

---
**Test Adımı**: pipeli çalıştır ve 035_contract_data.json dosyasında model/dosya sayılarını ver]
