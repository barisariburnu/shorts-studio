# Yayın kontrolleri

Şablondaki 13 kanal ve platform eşlemesi mevcut Postiz çalışma alanından çözülür. Hesap kimliğinde, API adresinde ya da etkin kanal listesinde değişiklik algılanırsa dağıtımın yayın izni yeniden kontrol edilir.

## Çalışma

- Tüm videolar 1080 × 1920, 30 kare/sn, H.264 ve stereo AAC 48 kHz olarak denetlenir. Her video için Postiz’e bir medya yüklenir. The Second Reply ve Daybreak Prayer, YouTube ve Facebook’u aynı anda ve aynı medya kimliğiyle tek planlama isteğine ekler. Ayetlerden Hikayeler, YouTube, Facebook ve Instagram’a aynı medya kimliğini ve saati verir.
- Yayın planı `scheduled` olarak kaydedilir. `published` için Postiz'in aynı hedefte yayımlandı kaydı ve tanınan platform bağlantısı gerekir. Bu, sağlayıcı beyanı ve URL biçimi denetimidir. Hesap dışından videoyu izleyerek herkese açık olduğunu bağımsız biçimde kanıtlamaz. `VERIFYING_PUBLIC` tek başına başarı sayılmaz.
- Postiz’in MP4 adresi sosyal ağlar tarafından oturum açmadan HTTPS ile okunabilir olmalı. URL kimlik doğrulama sayfasına veya bot engeline düşüyorsa Meta ve Instagram aktarımı başarısız olabilir. İlk yayınla her platformun gerçek Reel/Short görünümünü kontrol et. Varsayılan yükleme yolu `/uploads/` altındadır.
- Maç çizimleri önceden başlar. Postiz’e aktarım yayına en fazla 95 dakika kala yapılır. Platformlar kendi yükleme sınırlarını uygular. [Postiz istek sınırları](https://docs.postiz.com/public-api/introduction)
- Geçişten önceki sağlayıcı planları kayıtlı kimlik ve saatleriyle tekrar gönderime karşı korunur.
- Ayetlerden Hikayeler açıklamaları temsili 3B animasyonu ve yapay ses kullanımını belirtir. Postiz 2.26.2’nin Facebook sağlayıcısı Meta’nın yerleşik AI bilgi etiketini iletmez. [Meta AI etiketleri](https://about.fb.com/news/2024/04/metas-approach-to-labeling-ai-generated-content-and-manipulated-media/)

## Hata ve tekrar koruması

Planlama öncesinde hedef, başlık ve zaman kontrol edilir. İşlem `submitting` olarak diske yazılır. İstek cevabı kaybolursa Postiz’de aynı hedef ve başlıkla ±3 dakika içinde tek bir eşleşme aranır. Birden fazla aday veya yetersiz veri halinde belirsiz kayıt bekler. İki hedefli isteğin uygulanması kısmi kalırsa doğrulanabilen kayıt kimliği saklanır. Belirsiz hedef için ikinci istek yapılmaz.

Postiz için tek belirsiz adayın gerçek kimliği biliniyorsa `python studio.py recover returnreplay --platform instagram --post-id POSTIZ_KIMLIGI` çalıştırılabilir. Hiçbir kaydın oluşmadığı hem sağlayıcıda hem platformda doğrulanmadan `--confirmed-absent` kullanma. Doğrudan hedeflere Postiz komutu uygulanmaz. Kimlik uyuşmazlığında eski görevleri yeniden başlatma. Sunucunun kendi tekrarları ve başka araçların yayınları uçtan uca bir kez teslim garantisinin dışındadır.

[Postiz hesapları](https://docs.postiz.com/public-api/integrations/list) · [Instagram](https://docs.postiz.com/public-api/providers/instagram) · [Facebook](https://docs.postiz.com/public-api/providers/facebook) · [YouTube](https://docs.postiz.com/public-api/providers/youtube)

