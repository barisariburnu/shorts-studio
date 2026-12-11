# Ayetlerden Hikayeler

[Kanal markası ve hesap adresleri](../brand-assets/profiles.md#ayetlerden-hikayeler), [fon ve ortam sesleri](../assets/ayetlerden-hikayeler/) ve [altyazı yazı tipleri](../renderer/fonts/lora/) Studio içinde saklanır.

Başlangıç yayınları 12.00, 16.00 ve 20.00 TSİ’dir. Üretim iki saat önce başlar. [Haftalık görev](HAFTALIK.md) yeni işlerin saatlerini güncelleyebilir. Her bölümün **tek ses kaydı ve tek MP4 dosyası** vardır. YouTube Shorts, Facebook Reels ve Instagram Reels, Postiz’de aynı yüklemeyi ve yayın zamanını kullanır. Platformların kendi yeniden kodlamaları değişebilir.

## Senaryo ve süre

**Yeni video üretimi örnek metin onayı bekliyor.** Kanal profilindeki `editorial_approved_version` alanı boşken yeni Ayet videosu üretilmez. Kullanıcı örnek metni açıkça onayladığında bu alan onaylanan editoryal sürümle eşleştirilir. İlgili sürüm değiştiğinde yeni örnek onayı gerekir. Önceden ücretli ses isteğine bağlanan işler kendi dosyalarıyla korunur.

Üretim, önceki kanalın `SENARYO-STANDARDI.md`, `URETIM.md` ve `voice.md` belgelerinden uyarlanan [anlatım standardını](../channels/ayetlerden-hikayeler/editorial.md) kullanır. Kur’an kıssası veya ayetteki örnek, baştan sona anlatının temelidir. Açılıştaki somut görüntü izleyiciye bir cevap vaat eder. İki geçiş cümlesi olayın değiştiği yerde bir ayrıntıyı öne çıkarır ve sonraki sahneler bu ayrıntıların karşılığını verir. Anlatı açılıştaki soruyu cevaplar. Son bölümde anlatıcı kıssadan çıkan manevi öğretiyi bugüne bağlar ve uygulanabilir bir davranış veya tek düşünme sorusu verir.

Her anlatım adımında ekranda ve seste ortak kullanılacak Türkçe satırlar ile 3B temaya uygun bir kadraj önerisi bulunur. Peygamber tasviri kullanılmaz. Kıssa bölümünde sure ve ayet bilgisi, yorum başladığında “Kıssadan Hisse” etiketi gösterilir. Yayın açıklamasında Diyanet bağlantısı bulunur. Bağımsız editör Kur’an aktarımını verilen özetle karşılaştırır, anlatımın akışını ve görüntü önerilerini denetler. İncelemeyi geçen metin yoksa iş bekler.

Kaynak listesinde 25 özet vardır. İlk kaynak Ra’d suresinin 17. ayetindeki su ve köpük örneğidir. Kaynak önceki bir işte kullanılmışsa sistem ilk uygun özete ilerler. Yeni edisyonda anlatım açısı değişir.

Anlatım 75–135 kelimedir. Süre sesin doğal akışına göre 40–90 saniye arasında tam saniyeye yuvarlanır. Kapanış için yaklaşık bir saniye bırakılır. Gerekirse tempo en fazla yüzde 12 artar. Süreye sığmayan kayıt bekletilir. Ses süresine göre altyazılar ve çekim sayısı yeniden hesaplanır. Üst sınır 2.700 karedir.

[Facebook Reels API](https://developers.facebook.com/docs/video-api/guides/reels-publishing/) bu gönderim yönteminde en fazla 90 saniyeyi destekler. [YouTube Shorts](https://support.google.com/youtube/answer/15424877?hl=en) bir dakikayı geçen ve etkin Content ID hak talebi bulunan Shorts videolarını engelleyebilir. İzinli müziğin kanal için hak talebi yaratmadığını kontrol et.

## Üç boyutlu üretim

`visual_style` ayarı `cinematic-3d`. Docker imajının derleme aşaması C++17, OpenMP ve Embree 4 kullanır. Çalışma sırasında CPU yeterlidir. Türkçe kanalın ayrı işlem sırası vardır. İngilizce ve veri kanalları Türkçe filmin bitmesini beklemez.

- `ant` için karınca, yuva, vadi, kuşlar ve güneş ışığı sahneleri önceki filmin özgün kodundan gelir. 12 çekimin zamanları 24 kare/sn kurgudan 30 kare/sn çıktıya çevrilir. Özel efekt katmanında adım, kanat ve karınca sesleri bulunur.
- `tree`, `ship`, `night`, `wheat`, `mountain`, `rain`, `birds`, `palm` ve `water` için 3B geometri, kamera hareketi ve bölüme bağlı görsel çeşitlilik kullanılır. Süreye göre her tema 12–27 çekim içerir. Bu bölümlere hafif doğa sesi eklenir.
- Türkçe altyazılar anlatımdaki kelime zamanlarına göre en fazla dört sözcük halinde yazılır. Açık renkli metin ile altın vurgular kullanılır. Yorum başlayınca kaynak etiketi yerini “Kıssadan Hisse”ye bırakır.
- Kareler doğrudan birleştiriciye ve FFmpeg’e akıtılır. Geçici yazı katmanları render sonunda temizlenir. MP4 için 1.200–2.700 kare, 1080 × 1920 çözünürlük, 30 kare/sn, H.264, AAC stereo ses ve süre denetlenir. Son MP4 ve aktif işin diğer dosyaları üç yayın bağlantısı doğrulanınca temizlenir. Motor eksikse ücretli seslendirme başlatılmaz. Yedek iki boyutlu şablona otomatik geçiş yapılmaz.

## Ses ve erişim

- `ELEVENLABS_API_KEY` üç sesli kanalın ortak anahtarıdır. Anahtarın ses ve abonelik okuma ile ses üretme yetkisi olmalıdır. Anahtarı Git dışında sakla.
- `ELEVENLABS_MONTHLY_CHARS` üç kanalın UTC takvim ayındaki ortak karakter sınırıdır. Mevcut 32.000 karakter sınırı devam eder. Sınıra ulaşıldığında yeni ücretli ses bekler.
- Model `eleven_v4`, ses Seyfullah Kartal, dil `tr`. Sağlayıcıda ses erişimi, kota, model veya karakter zamanları eksikse üretim bekler. Ücretli çağrı sonrası yanıt belirsizse aynı metin yeniden gönderilmez.
- Ham ses yanıtı aktif işin klasöründe saklanır. `var/cache/elevenlabs.sqlite3` ortak karakter defteridir. Eski `var/ayet-audio/elevenlabs.sqlite3` dosyasındaki rezervasyonlar ilk ücretli ses denemesinde bir kez içe alınır. Eski dosya korunur. Belirsiz bir ücret oluştuğunda yeni istek vermeden önce sağlayıcı geçmişini kontrol et.
- Mevcut kanal için onaylı [kanal fonu](../assets/ayetlerden-hikayeler/kanal-fonu.mp3) SHA-256 ile doğrulanır. Dosyayı değiştirmek üretimi engeller. Bu dosyayı herkese açık bir repoda yeniden dağıtma izni ayrıca değerlendirilmelidir. Paket içerdiğinden özel repo kullan.
- Docker dışında aynı sistem kütüphaneleriyle çalıştırmak için Debian 13 üzerinde `g++`, `libembree4-4` ve `libgomp1` gerekir. `export CINEMA_BIN="$(mktemp -d)"` ve `sh renderer/cinema/build.sh "$CINEMA_BIN"` komutları tüm motorları derler. Compose kullanıcıları için bu işlem otomatik yapılır.
- Yerel kontroller için `python -m unittest tests.test_ayet -v` ve `node --test renderer/test-ayet.cjs` kullanılabilir. Bu testler gerçek hesapları kullanmaz.
