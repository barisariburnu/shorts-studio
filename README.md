# Shorts Studio 6

Beş kanalın üretimini ve yayınını tek bir özel GitHub deposundan yönetir. Docker Compose dışında zamanlayıcı kurulmaz. Studio servislerinin web arayüzü ve dışarıya açık portu yoktur. İlk açılışta canlı üretim ve yayın kapalıdır.

**[İlk kurulum ve geçiş](BASLA.md)** · [Sunucu değişikliği](docs/TASIMA.md) · [Temizlik](docs/DISK.md) · [Postiz kurulumu](docs/POSTIZ_SERVER.md)

Depo kökündeki `docker compose up -d --wait` komutu Studio ve Postiz’i `shorts-studio` projesinde çalıştırır. Studio konteynerinin adı `shorts-studio` ve tüm servisler `compose.yaml` içinde tanımlıdır.

## Başlangıç takvimi

| Kanal | Kanal saati | Video | Hedefler |
|---|---|---|---|
| [Ayetlerden Hikayeler](docs/AYET.md) | İstanbul 12.00, 16.00, 20.00 | 3 × 40–90 sn, 3B, senaryo onayı bekliyor | YouTube, Facebook, Instagram Postiz |
| [MatchdayArcade](docs/MATCHDAY.md) | İstanbul 09.30 seçim, 11.00’den itibaren 15 dakika arayla | Uygun maç başına 52 sn | YouTube, Facebook, Instagram Postiz |
| [ReturnReplay](docs/RETURNREPLAY.md) | İstanbul 11.30 → 12.00, 19.30 → 20.00 | 2 × 58 sn | YouTube, Facebook, Instagram Postiz |
| The Second Reply | New York 08.30, 12.30, 19.00 | 3 × 40 sn | YouTube, Facebook Postiz |
| Daybreak Prayer | New York 07.00, 11.00, 15.00 | 3 × 40 sn | YouTube, Facebook Postiz |

Saatler hedeflenen yayın zamanlarıdır. Önceden planlanmış saatler, kaynak erişimi, sağlayıcı onayları ve kota sonucu değiştirebilir. Her bölüm hedeflerinde tek video ve ortak yayın saati kullanır. MatchdayArcade kulüpleri güncel UEFA ilk 50, A millî takımları FIFA ilk 20 şartıyla seçer.

## Çalışma düzeni

| Compose servisi | Sorumluluk | Kalıcı disk |
|---|---|---|
| `studio` | Takvim, seçim, Türkçe ve İngilizce sesli video üretimi, tüm yayınlar ve temizlik | `studio-data`, `studio-login` ve iki üretim diski |
| `matchday-render` | Anlatıcısız maç animasyonu. Ağ bağlantısı kapalıdır | `match-jobs` |
| `replay-render` | Tarihsel veri doğrulaması ve fiyat grafiği | `replay-jobs` |

Üç servis aynı Dockerfile içindeki `worker` hedefinden kurulur. İki çizim servisi yalnız kendi diskini alır. Yayın anahtarları ve Codex oturumu Studio'da kalır. Ayrı çalışan iki çizim servisi için servis başına 2 CPU ve 2 GiB bellek üst sınırı tanımlıdır. Sunucu kapasitesine göre kaynak sınırlarını değiştir. Standart kurulumun ek veritabanı veya mesaj kuyruğu ihtiyacı yoktur.

`engine.worker` tek bir zamanlayıcı kilidi alır. Veri kanalları, Türkçe içerik, İngilizce içerik ve saat analizi bağımsız çalışır. Her grup yaklaşık dakikada bir kontrol edilir, bir önceki tur bitmeden yenisi başlamaz. İngilizce kanalların üretim kontrolü 15 dakikada bir yapılır ve en fazla dört gelecek video sırada tutulur. Yayın saatini Postiz uygular. Codex, metin yazma ve denetleme işlerinde kullanılır.

## Beş kanalda günlük sınır

The Second Reply, Daybreak Prayer ve Ayetlerden Hikayeler için günde üç, ReturnReplay için iki yayın saati vardır. Dört kanalda da bir kanalın yayınları arasında en az dört saat kalır. [MatchdayArcade](docs/MATCHDAY.md) uygun maçları başlama sırasıyla 11.00 TSİ’den itibaren 15 dakika arayla planlar. Kaçan saatler için toplu telafi yapılmaz. Eski kurulumdan taşınmış tarih ve kimlikler tekrar gönderime karşı korunur.

İngilizce kanalların `schedule.json` dosyaları New York saatine göre üç ortak YouTube ve Facebook saati tanımlar. Postiz her bölüm için bir MP4 yüklemesi ve iki hedef içeren tek planlama isteği alır. Arama odaklı açıklamalar `descriptions.json` dosyalarında bölüm başına yazılmıştır. Kanal başına ilk 30 metin 10 gün yeter. Sonraki bölümlerde Codex CLI taslağı ve bağımsız inceleme çalışır. Üç sesli kanal tek ElevenLabs hesabını ve ortak aylık karakter sınırını kullanır. Kota veya uygun kaynak biterse yeni üretim bekler.

**[Haftalık saat analizi](docs/HAFTALIK.md)** her pazartesi 04.15 TSİ’de Docker içinde çalışır. Uygun ölçümler destekliyorsa sabit ortak saatleri yeni işler için haftada en fazla 30 dakika kaydırır. MatchdayArcade’in fikstür takvimi sabittir. Takvimi görmek için `python studio.py weekly` kullan.

- [YouTube Shorts önerileri](https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts&hl=en) zorunlu bir asgari sıklık belirtmez. [Abone bildirim sınırı](https://support.google.com/youtube/answer/9336507?hl=en) kanal başına 24 saatte üçtür. [Yükleme kotaları](https://support.google.com/youtube/answer/10383400?hl=en) değişebilir.
- Facebook gönderileri, bölüme ait aynı özgün videoyu kullanır. [Meta’nın özgünlük yaklaşımı](https://about.fb.com/news/2026/03/rewarding-original-creators-on-facebook/)
- `python studio.py performance` komutu erişilebilen yedi günlük sonuçları kanal, platform ve saat bazında özetler. Bir, iki ve üç paylaşımlı günleri ayrı gösterir. Aynı günün bütün gönderileri için ölçülemeyen toplamları dışarıda bırakır. Saat görevi sıklığı ve harcama limitlerini değiştirmez.

## Uyarlama kapsamı

Ayetlerden Hikayeler’in senaryo standardı kaynak anlatıyı izler. Açılışta verilen söz iki somut çapa ve bunların cevaplarıyla ilerler. Kapanış, kıssadan çıkan bir manevi öğretiyi gündelik yaşama bağlar. Senaryo ekranda görülecek ayrıntıları ve anlatımı birlikte tarif eder. Yeni örnek metnin onayı gelene kadar Ayet üretimi bekler. 3B üretim Dockerfile içinde derlenen motorla CPU üzerinde çalışır. Maç motoru özgün disklerle simülasyon üretir. ReturnReplay’de Binance Spot, ECB ve BLS verileri kullanılır. Temel kaynaklar ve testler kanal belgelerinde açıklanır.

## Doğrulama

```bash
python tools/compose_full.py --check
python -m unittest discover -q
node --test renderer/test.cjs renderer/test-faith.cjs renderer/test-ayet.cjs
python tools/smoke.py
```

Yerel testler için Python 3.11+, Node 20+, paket bağımlılıkları, tzdata ve FFmpeg gerekir. Kurulum imajı bunları sağlar. GitHub Actions aynı kontrolleri, Compose doğrulamasını ve kapalı çalışma denemelerini çalıştıracak şekilde ayarlanmıştır. Coolify dağıtımıyla ilgili adımlar [BASLA.md](BASLA.md) içindedir.

