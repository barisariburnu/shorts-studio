# Kurulum ve ilk geçiş

## Studio 5’ten yükseltme

Mevcut özel Shorts Studio depo ve disklerini koru. Yeni sürümde zaman analizi aynı studio servisinde çalışır. Ek cron, saat görevi veya sunucu kurulumu gerekmez. Mevcut takvimi ve sıraya girmiş işleri sakla. Önceden gönderilmemiş eski karınca senaryosu durdurulur. Dışarıda önceden planlanan yayınlara dokunulmaz. Hesaplar değişmiyorsa Studio 5 eşleşmeleri kullanılabilir. Çalışan iki kopyanın aynı hedefe göndermesine izin verme. Başlangıç ve yükseltme sırasında `STUDIO_LIVE=false` ile denetle.

## Studio 4 kullanıyorsan

Mevcut Studio 4 disklerini koru. Yeni kodu `STUDIO_LIVE=false` ile dağıt. Önceden TikTok için Buffer’a iletilen ileri tarihli planlar sağlayıcıda kalabilir. Bunları eski sağlayıcının takviminde kontrol et ve yayınlanmasını istemediklerini oradan iptal et. Eski zamanlayıcıyı kapat. Artık bu hedefe ait anahtarı Coolify ortamından kaldırabilirsin. Bu sürüm eski servise bağlanmaz.

Studio terminalinde `python -m engine.server arm` komutuyla kalan hesapları doğrula. Kaldırılan hedef beklenen eski eşleşmeyse yerel yayın ve temizlik listesinden çıkarılır. Eski servise iletilmiş olabilecek açık kayıtların numarası, zamanı ve varsa uzak kimliği durum dosyasındaki `external_review` alanına alınır. Başka hesap değişiklikleri reddedilir. `python studio.py status` ile durumu kontrol ettikten sonra aynı disklerle geçişi tamamla. Henüz dışarıya iletilmemiş eski maç paketi ve artık kullanılmayan saatlerdeki işler durdurulur. Sağlayıcıya daha önce ulaşmış işler tek taraflı iptal edilmez. V4 kuyruklarını taşımıyorsan normal kuruluma geç.

## 1. Yeni özel repo

Arşivin içindeki dosyaları **boş ve özel** bir `shorts-studio` deposunun köküne çıkar. `Dockerfile`, `compose.yaml`, `.github`, `.gitignore` ve `.dockerignore` doğrudan kökte olmalı. Eski deponun Git geçmişini, .env dosyalarını, oturumları ve medya arşivini taşıma. Kanal fonunun ve içeriklerin haklarını korumak için repoyu gizli tut.

Kökteki `compose.yaml` Studio ve Postiz’i tek Compose projesi olarak çalıştırır. Postiz’in ters vekil, gizlilik sayfası ve Temporal yapılandırma dosyalarını `deploy/postiz-local/` altında hazır bulundur. Sunucuya geçerken bu dosyaları, Docker veri disklerini ve ortam ayarlarını [taşıma rehberine](docs/POSTIZ_SERVER.md) göre hazırla. Çalışan bir Studio yayın işçisi yeterlidir.

## 2. Bir defalık bağlantılar

Şablon `deploy/studio.env.example` içindedir. Yerel Compose için kökte `.env` kullanabilirsin. Coolify'da değerleri çalışma zamanı değişkenleri olarak ver. Canlı anahtarları Git, sohbet ve build argümanlarından uzak tut. İlk ayar `STUDIO_LIVE=false`.

| Değişken | Değer |
|---|---|
| `STUDIO_CHANNELS` | Şablondaki beş kodu koru. Yalnız hazır kanallarla başlamak istiyorsan virgüllü listeyi daralt. |
| `POSTIZ_BASE_URL`, `POSTIZ_API_KEY` | Sonu `/api/public/v1` ile biten HTTPS API adresi ve ilgili çalışma alanı anahtarı. Mevcut yayın defteriyle taşırken onaylanmış API adresini koru. |
| `REPLY_*`, `PRAYER_*`, `MATCH_*`, `REPLAY_*`, `AYET_*_ID` | Şablondaki ilgili Postiz integration.id değerleri. İsim tam ve tekil eşleşiyorsa otomatik bulunur. Hesap adları fark ediyorsa açıkça kimlik ver. |
| `ELEVENLABS_API_KEY` ve `ELEVENLABS_MONTHLY_CHARS` | The Second Reply, Daybreak Prayer ve Ayetlerden Hikayeler’in paylaştığı anahtar ve aylık toplam karakter sınırı. Anahtar, kullanılan seslere ve abonelik denetimine erişebilmeli. |
| `STUDIO_POSTIZ_GC` | Varsayılan false. Yalnızca Studio'ya ayrılmış tam kurulumda, yerel yüklemeleri temizlemek için ilk üretim öncesinde true yap. [Disk kapsamı](docs/DISK.md) |

**Bütçe kontrolü.** İki İngilizce kanaldaki ilk 60 senaryoda toplam 25.481 konuşma karakteri vardır. Üç sesli kanalın her biri için günde üç bölüm üretildiğinde aylık ihtiyaç metinlerin uzunluğuna ve önbellekteki kayıtlara bağlıdır. Ortak 32.000 karakter sınırı dolunca yeni ses üretimi bekler. Her platform aynı ses kaydını ve MP4 dosyasını kullanır. Ayetlerden Hikayeler’in mevcut Postiz Facebook Sayfası bağlantısı da `arm` sırasında doğrulanır.

Tam kurulum için ayrıca `deploy/postiz.env.example` içindeki Postiz ayarlarını tanımla. İlk dağıtım sonrası **studio** konteyner terminalinde çalıştır.

```bash
codex login --device-auth
codex login status
python studio.py doctor
python studio.py accounts
python studio.py status
```

Codex oturumunu bir kez kendi hesabınla onayla. Senaryo üretiminde istenen `gpt-6.2-sol` ve `high` sabittir. Hesapta gerçek erişim `arm` aşamasında sınanır. Model veya ElevenLabs erişiminin bu sürümde çalıştığı canlı hesaplarla doğrulanmadı. Yeni model veya farklı ödeme yöntemine kendiliğinden geçilmez. Sadece iki sessiz kanal seçildiğinde Codex ve ElevenLabs gerekmez.

## 3. Eski kayıtların son farkı

İlk koruma listelerinde GitHub'da görülen 11 Ayetlerden Hikayeler bölümü, 88 maç kimliği ve 5 ReturnReplay bölümü vardır. Bunlar yayın başarı sayıları değildir. 011 numaralı Ayetlerden Hikayeler ile 005 numaralı ReturnReplay bölümünde planlı kayıtlar görülüyor. Maçların bir bölümünde eksik hedef durumu bulunuyor. Bunları yeniden gönderme. Eski sağlayıcılarda bekleyen planların saatini ve hesabını kontrol et.

1. Eski görevleri kontrollü durdur. Aktif video ve sağlayıcı planlarını eski kurulumda sonuçlandır. Git dışı son yayınları, planları ve belirsiz yanıtları kontrol et. Eski kayıtlar bu paket tarafından iptal edilmez, tekrar gönderilmez ve silinmez.
2. Kaynakta daha yeni kayıtlar varsa yeni repo kökünde Python 3.11+ ile aşağıdaki komutu çalıştır. Kaynağı salt okunur açar. Etkin SQLite günlüğü varsa tutarlı bir anlık görüntü al. Bu komut yalnız `temp/cutover.json` üretir. Kimlik ve saatler dışında eski içerik ya da hesap bilgisi aktarılmaz.
3. Sadece bu küçük JSON dosyasını sunucuda `temp/` altına aktar. Hedefi canlı yayın kapalıyken güncelle. Aşağıda ilk satır Windows kaynak, ikinci satır Linux hedef içindir.

```bash
python tools/stage.py "D:\Workspace\yt"
docker compose exec -T studio python -m engine.history --stdin < temp/cutover.json
```

Coolify veya tam kurulumda çalışan projenin gerçek Compose dosyası ve proje adını kullan. İçe aktarma tekrar çalıştırılabilir, var olan engelleri kaldırmaz. Aktarım yalnız tekrar önleme içindir. Planlı eski videoları üstlenmez. Eski adı değişen bir konuyu yalnız kimlikten anlamak mümkün olmayabilir. Nihai fark aktarıldığında `temp/` klasörünü kaldırabilirsin. Repo, imaj ve üretim süreci bu klasöre bağlı değildir.

## 4. Canlıya geçiş

Studio terminalinde aşağıdaki komut eşleşmeleri ve gerekli hesapları doğrular. İçerik diline göre küçük bir Codex doğrulama isteği gönderebilir. Gönderi oluşturmaz ve ses satın almaz.

```bash
python -m engine.server arm
```

Tüm hedefler doğruysa ve eski yayın görevleri kapalıysa `STUDIO_LIVE=true` ile üç servisi birlikte yeniden dağıt. Bu andan itibaren ses kredisi kullanılabilir ve herkese açık gönderiler planlanabilir. Bu aşama dosyaları hazırlarken çalıştırılmadı. Boş veya farklı yayın defteri otomatik devreye alınmaz.

| Studio terminali | İşlev |
|---|---|
| `python studio.py status` | Son işlerin platform bazında durumları |
| `python studio.py performance` | Yedi günlük medyanlar ve bir, iki, üç yayınlı günler |
| `python studio.py weekly` | [Haftalık saat ayarları](docs/HAFTALIK.md) ve veri durumu |
| `python -m engine.worker --health` | Zamanlayıcı kontrolü |
| `python studio.py pause returnreplay` | Yeni işleri durdurur. Mevcut planlar sağlayıcıda kalır. |
| `python studio.py cleanup` | Onaylı işlerin yerel temizliği |

Belirsiz yanıtlar için [yayın kontrollerini](docs/POSTIZ.md) oku. Günlükler `var/studio-en.log`, `var/studio-tr.log`, `var/studio-data.log` ve `var/studio-analysis.log` içindedir. Tek kanal hatasında diğer gruplar çalışmaya devam eder. Konteyner sağlığı yayın başarısı anlamına gelmez. Hesap izni sona erdiğinde tekrar giriş gerekebilir.

## 5. Sonraki sunucu değişiklikleri

Git ile aynı sürümü al. İlk geçişi tekrar uygulama. [Şifreli disk taşıma rehberi](docs/TASIMA.md) ile bekleyen işleri, yayım kimliklerini, bütçe kayıtlarını ve bağlantıları aktar. Kaynak ve hedefi aynı anda çalıştırma. Her iki makinedeki Compose değişkenlerini gizli kasa üzerinden eşleştir. Eski diski silmeden hedefte en son yayın ve plan kimliklerini kontrol et.

