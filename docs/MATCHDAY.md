# Matchday Arcade

Studio, İstanbul saatiyle **09.30’da** günün ESPN fikstürünü değerlendirir. İlk uygun maç **11.00’de** yayımlanacak şekilde planlanır. Sonraki maçlar başlama sırasıyla **15 dakika** arayla yerleştirilir. Başlama saati aynıysa küçük ESPN maç kimliği önce gelir. Bir maçın YouTube, Facebook ve Instagram planları aynı saati kullanır. Maç sayısı için editoryal üst sınır yoktur. Aynı güne sığan son saat 23.45’tir. Geçmiş yayın saatleri için toplu telafi yapılmaz.

## Maç seçimi

ESPN’in aynı ve bir önceki güne ait fikstürlerinden başlama saati İstanbul takviminde o güne düşen maçlar değerlendirilir. ESPN maç kimliğine göre tekilleştirme yapılır ve geçmişte işlenmiş kimlikler atlanır. Elemeler, ön turlar, genç ve rezerv takımlar, ertelenen, iptal edilen, yarıda kalan, askıya alınan veya hükmen sonuçlanan maçlar ve kesin başlama saati bulunmayan kayıtlar seçilmez. [ESPN fikstürü](https://www.espn.com/soccer/fixtures)

| Turnuva | Seçim şartı |
| --- | --- |
| FIFA Dünya Kupası ve UEFA Avrupa Şampiyonası | Ana turnuvadaki A millî takım maçında takımlardan en az biri güncel FIFA erkek millî takım sıralamasının ilk 20’sinde olmalı. |
| UEFA Şampiyonlar Ligi, UEFA Avrupa Ligi ve UEFA Konferans Ligi | Takımlardan en az biri güncel beş sezonluk UEFA erkek kulüp katsayısı sıralamasının ilk 50’sinde olmalı. |
| Premier League, La Liga, Bundesliga, Serie A ve Ligue 1 | Takımlardan en az biri güncel beş sezonluk UEFA erkek kulüp katsayısı sıralamasının ilk 50’sinde olmalı. |

UEFA kulüp katsayısı tablosunda 1–50 arasındaki her sıra ve her kulüp bir kez bulunmalı. Kaynak tarihi fikstür gününden sonra veya 60 günden eski olamaz. Tablo doğrulanamazsa UEFA kulüp turnuvaları ile beş yerel lig bekletilir. [UEFA katsayı yöntemi](https://www.uefa.com/nationalassociations/uefarankings/club/) · [Okunan katsayı tablosu](https://coefficientranking.com/en/clubs/)

FIFA erkek sıralamasının ilk 20 sırası güncel resmî tablodan doğrulanır. Tablo doğrulanamazsa millî maçlar bekletilir. Seçim kaydı eşleşen takımların adını, sırasını, kaynak adresini ve tablo tarihini saklar. [FIFA erkek millî takım sıralaması](https://inside.fifa.com/fifa-rankings/world-ranking/men)

## Çevrimdışı tekrar denemesi

Eski seçim defterinin kapalı SQLite kopyası üzerinden arşivdeki maçlarla seçim denetimi yapılabilir.

```bash
python tools/replay_matchday.py temp/gecis/channels/matchday-arcade/tools/automation/data/production.sqlite3 2026-12-10
```

Arşiv yalnız eski seçim defterine giren maçları kapsar. O gün erişilebilir UEFA tablosunun HTML kopyası `--coefficients <dosya>` ile verilebilir. `--fifa-ranking <dosya>` FIFA’nın edisyon kaydını `schedule`, o edisyonun resmî sıralama yanıtını `table` alanında içeren JSON kopyasını okur. Çevrimdışı deneme, sağlanan tablolardaki doğrulanmış takımları kullanır. Deneme sağlayıcılara bağlanmaz ve geçmiş işleri kuyruğa almaz.

## Görüntü ve test

Özgün simülasyon 52 saniye, 1080 × 1920, 30 kare/sn, H.264 ve stereo AAC biçimindedir. Aynı fikstür bilgisi aynı simülasyon skorunu üretir. Studio ESPN armalarını çizim işi için hazırlar. Ağ erişimi olmayan çizim servisi özgün stadyum görselini, filigranı ve ses efektlerini kullanır. Seslendirme kullanılmaz. Linux çizim servisi özgün System.Drawing şablonunu Mono ile çalıştırır. Segoe UI Semibold yerine Liberation Sans Bold, Arial Black yerine DejaVu Sans Bold kullanılır. [Kanal markası](../brand-assets/profiles.md#matchday-arcade) · [Çizim kaynakları](../renderer/matchday-arcade/)

`python -m unittest tests.test_matchday -v` yayın hesabına bağlanmadan sentetik fikstürleri, sahte veri akışlarını ve özgün çizimin tohum ile marka dosyası yollarını sınar.
