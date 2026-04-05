🧠 CLAUDE CODE IMPLEMENTATION BRIEF: AUTONOMOUS SOFTWARE ENGINEERING SYSTEM

1\. MİSYON VE TEMEL KURAL

Bu proje bir "Sıfırdan Yazma" (Rewrite) projesi değildir. Mevcut çalışan kod tabanını, "değişiklik taleplerini yönetebilen, yaşayan bir yazılım ofisine" dönüştürme projesidir.



YASAK: Mevcut mimariyi silmek, çalışan modülleri (pipeline.py, core, modules vb.) yok saymak, her şeyi baştan üretmek.



ZORUNLU: Mevcut yapının üzerine katmanlar eklemek (Extend), mevcut akışı sarmalamak (Wrap) ve güncellemeleri kontrol altına almak (Control).



2\. SOURCE OF TRUTH (GERÇEKLİK HİYERARŞİSİ)

Sistemin kafasının karışmaması için "Tek Gerçek" şu hiyerarşiye göre belirlenmelidir:



Execution Truth (Uygulama Gerçeği): Çalışan backend kaynak kodu (app/backend/\*\*).



Interface Truth (Arayüz Gerçeği): openapi.json (Koddan üretilmiş güncel spec).



Design Truth (Tasarım Gerçeği): PRD ve Requirements belgeleri.



Mapping Layer (Eşleştirme): contract\_data.json (Asla mutlak gerçek değildir, sadece bir köprüdür).



3\. ARTIFACT HIERARCHY \& INVALIDATION (GEÇERSİZ KILMA)

Sistem, bir parça değiştiğinde nelerin bozulacağını bilmelidir:



Schema değişirse: openapi.json, Frontend Hook'ları ve Testler "Invalid" sayılır.



Router değişirse: openapi.json ve Frontend Servisleri "Invalid" sayılır.



Kural: Geçersiz kılınan her artifact, sistem tarafından otomatik olarak "Refresh" (Yenileme) listesine alınmalıdır.



4\. YENİ EKLENECEK KATMANLAR (FAZLAR)

FAZ 1: State \& Artifact Management (Durum Yönetimi)

Dosyalar: state/project\_state.py, state/artifact\_registry.py



Görev: Tüm model, route ve dosyaların hash değerlerini tutmak. Değişiklikten önce ve sonra "Snapshot" alarak geri dönüş (rollback) imkanı sağlamak.



FAZ 2: Impact Analyzer (Etki Analizi)

Dosya: modules/impact\_analyzer/agent.py



Yöntem: Hibrit Analiz.



Statik: AST ve Import grafiği üzerinden teknik bağımlılıklar.



Semantik: LLM üzerinden "Bu değişiklik iş mantığında nereyi etkiler?" yorumu.



FAZ 3: UpdateWriter (Yama Mekanizması) - KRİTİK

Dosya: modules/code\_writer/update\_agent.py



Kural: Tamamen yeniden yazmak (Full Rewrite) varsayılan olarak yasaktır.



Yöntem: Mevcut dosyayı oku → Değişikliği anla → Minimal yama (Patch) uygula.



Fallback: Eğer değişiklik dosyanın %70'inden fazlasını etkiliyorsa, PM Agent onayıyla "Full Rewrite" yapabilir.



FAZ 4: CT Memory (Hata Hafızası)

Dosya: modules/code\_tester/memory.py



Görev: fail\_log.json tutmak. CT bir hatayı bir kez yaptıysa, bir sonraki denemede aynı çözümü denememeli (Balık hafızası engellenmeli). Başarısız paternler yeni prompt'a "Negatif Kısıt" olarak eklenmelidir.



FAZ 5: PM Agent (Orkestrasyon)

Dosya: orchestration/project\_manager.py



Görev: Mevcut pipeline.py'yi sarmalamak. Talebi alıp "Create / Update / Refactor" sınıflandırması yapmak ve "Devam/Dur/Tekrar" kararlarını vermek.



5\. AUDIT TRAIL \& ROLLBACK (GÜVENLİK)

Tüm güncelleme denemeleri runtime/audit/ altında loglanmalıdır.



Rollback Tetikleyicisi: Test başarı oranı düşerse veya CT döngüsü 3 seferden fazla başarısız olursa; sistem otomatik olarak pre\_update snapshot'ına geri dönmelidir.



6\. CLAUDE CODE İÇİN ÖZEL TALİMATLAR

Kod Kalitesi: Ürettiğin kod "Production-ready" olmalı. Modüler ve geri dönük uyumlu olmalı.



Cerrahi Müdahale: Mevcut pipeline.py'nin içindeki mantığı bozma, onu çağıran veya yöneten üst sınıflar yaz.



Local LLM Dostu: Context'i şişirmemek için büyük dosyaları parçalayarak analiz et (Segmentation).



Dürüstlük: Eğer bir güncelleme mevcut mimariyi bozacaksa, kodu yazmadan önce durumu PM katmanında raporla.

