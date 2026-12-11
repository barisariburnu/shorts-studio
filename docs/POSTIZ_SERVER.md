# Postiz’i Studio ile aynı Compose projesinde kullanma

## Mevcut bağlantıyı koru

Studio ve Postiz kökteki `compose.yaml` dosyasını kullanır. Aynı makinede çalışan bir kurulumu birleştirirken Compose proje adını, Postiz disklerini ve yayın defterindeki HTTPS API adresini koru. `POSTIZ_BASE_URL` için kendi Postiz adresini kullan ve sonuna `/api/public/v1` ekle.

## Yeni Postiz kurulumu

1. Postiz için bir HTTPS alan adı hazırla. `compose.yaml` dosyasının başvurduğu `deploy/postiz-local/` dizinine Postiz Nginx yapılandırmasını, Meta gizlilik sayfasını ve Temporal dinamik yapılandırmasını yerleştir. Var olan bir kurulumu taşıyorsan bu dosyaları yedekten al.
2. HTTPS ters vekilini Postiz’e yönlendir. Doğrudan yerel Docker kurulumunda Postiz `127.0.0.1:4007` üzerinden erişilebilir.
3. **Environment Variables** bölümüne aşağıdaki Postiz değişkenlerini ve Studio’nun kendi ayarlarını gir. Sırları yalnızca çalışma anında ver. GitHub’a, Dockerfile’a, imaja veya derleme günlüklerine ekleme. İlk çalıştırmada otomatik yayın kapalı kalsın.
4. İlk yönetici kaydını yalnızca senin erişebileceğin geçici bir IP kısıtlaması altında yap. Bu şablonda `DISABLE_REGISTRATION=true` ilk kayıttan sonraki kayıtları ve Postiz’e OIDC ile girişi kapatır. Kayıt sonrası geçici kısıtlamayı kaldırırken paneli koru ve medya erişimini aşağıdaki gibi doğrula.
5. Google ve Meta’da gerekli izinleri hesap sahibi bir kez verir. Mevcut bağlantıların çalışıyorsa yeniden yetkilendirme yapma. Postiz’in ilgili çalışma alanından API anahtarını alıp Studio’nun `POSTIZ_API_KEY` alanına `Bearer` eklemeden gir. Hedefleri doğrulamadan yayın açma.

### Değişkenler

| Değişken | Değer |
|---|---|
| `POSTIZ_PUBLIC_URL` | `https://postiz.example.com` biçiminde, sonuna eğik çizgi, port veya `/api` eklemeden |
| `POSTIZ_JWT_SECRET` | Ayrı bir `openssl rand -hex 48` çıktısı |
| `POSTIZ_DB_PASSWORD` | `openssl rand -hex 32` ile üretilmiş parola |
| `POSTIZ_TEMPORAL_DB_PASSWORD` | İkinci ve farklı bir `openssl rand -hex 32` çıktısı |
| `POSTIZ_ENCRYPTION_KEY` | `openssl rand -base64 32` çıktısının tamamı. Sonundaki `=` işaretini koru. |
| `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` | Postiz’in Google OAuth uygulamasının istemci bilgileri |
| `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET` | Postiz’in Meta uygulamasının bilgileri |

Yeni kurulumda dört sırrı tek seferde **ekrana yazdırmadan** üretmek için güvenilir bir bilgisayarda proje kökünden aşağıdaki komutu çalıştırabilirsin. Dosya önceden varsa işlem durur. Coolify kullanıyorsan değerleri güvenli şekilde çalışma anı ayarlarına aktar. Coolify bu yerel dosyayı GitHub’dan okumaz. Dosyayı Git’e ekleme.

```bash
(
  set -euo pipefail
  set -C
  umask 077
  jwt=$(openssl rand -hex 48)
  db=$(openssl rand -hex 32)
  temporal_db=$(openssl rand -hex 32)
  encryption=$(openssl rand -base64 32)
  while IFS= read -r line; do
    case "$line" in
      POSTIZ_JWT_SECRET=) line+="$jwt" ;;
      POSTIZ_DB_PASSWORD=) line+="$db" ;;
      POSTIZ_TEMPORAL_DB_PASSWORD=) line+="$temporal_db" ;;
      POSTIZ_ENCRYPTION_KEY=) line+="$encryption" ;;
    esac
    printf '%s\n' "$line"
  done < deploy/postiz.env.example > deploy/postiz.env
)
```

`POSTIZ_PUBLIC_URL` ile sağlayıcı bilgileri bu komutta boş kalır. Onları ilgili ortamda doldur. Anahtarları ve yedeklerini bir gizli bilgi kasasında sakla. Yeniden dağıtımda dört değeri aynı tut. Boş olmayan PostgreSQL diskinde ortam değişkenini değiştirmek veritabanı parolasını güncellemez. Şifreleme anahtarını kaybedersen bağlı hesapların kayıtlı erişim anahtarları okunamayabilir.

### Yetkilendirme ve medya

- Google’a dönüş adresini `https://postiz.example.com/integrations/social/youtube` olarak gir.
- Meta’ya dönüş adresini `https://postiz.example.com/integrations/social/facebook` olarak gir.
- Postiz yerel yüklemeleri `postiz-uploads` diskinde tutar. Dışarıdan `https://postiz.example.com/uploads/…` üzerinden dosya indirilebilmelidir. Meta’nın erişeceği gerçek MP4 adresini oturum açılmamış bir bağlantıdan sına. Dosya 200 veya aralık isteğinde 206 yanıtıyla dönmeli. Giriş veya bot doğrulama sayfası, kısa süreli imza ve yalnızca yerel IP erişimi yayınları engelleyebilir. Bu alana özel belgeler yükleme.
- Studio konteynerinde `python studio.py accounts` ile hesap listesini kontrol et. Her marka için doğru YouTube kanalı ve Facebook Sayfası kimliğini seç. İlk planın durumunu hem Postiz’de hem ilgili platformda doğrula. [Hedef ve medya denetimleri](POSTIZ.md) ek ayrıntılar içerir.

## Çalışan Postiz’i taşıma

Yeni Compose kurulumu boş bir Postiz açar. Kullanıcıları, Facebook izinlerini, planlanmış gönderileri ve dosyaları otomatik olarak taşımaz.

1. Eski Postiz sürümünü, veri tabanı sürümlerini, depolama tipini ve mevcut alan adını kaydet. Çalışan sürüm ve kurulum biçimiyle uyumlu bir geri yükleme planı hazırla. Önce izole bir ortamda geri yüklemeyi dene. Şifreleme sağlayıcısı veya depolama türü farklıysa yeni şablonun `local` ayarlarını doğrudan uygulama.
2. Yeni plan üretimini durdur. Sıradaki gönderileri ve saatlerini kaydet. Aktif gönderiler bittikten sonra eski Postiz işçilerini durdur. Tutarlı yedek için Postiz PostgreSQL verilerini, Redis’i, varsa Temporal veritabanları ile Elasticsearch anlık görüntüsünü, `/config`, `/uploads` ve Studio’nun `var` dizinindeki yayın geçmişini koru. Başka bir depolama sağlayıcısı kullanıyorsan medya ve erişim ayarlarını ayrıca koru. PostgreSQL için sürümle uyumlu mantıksal yedek ve geri yükleme kullan.
3. JWT sırrını, mevcut şifreleme sağlayıcısını ve anahtarını, Google ve Meta uygulama bilgilerini, veritabanı erişimini ve çalışma alanı anahtarını koru. Alan adı değişiyorsa OAuth dönüş adreslerini güncelle ve bekleyen gönderilerdeki eski medya URL’lerinin erişilebilir kaldığını doğrula. Eski sürümden yükseltme gerekiyorsa [Postiz sürüm notlarını](https://github.com/gitroomhq/postiz-app/releases) incele.
4. Geri yüklenmiş tek kopyayı başlat. Postiz hesaplarını, mevcut planları, dosyaları ve Studio’nun yayın geçmişini karşılaştır. Daha önce planlanan içerikleri yeniden sıraya koyma. Eski otomasyonu kapalı bırak. Geri dönmek gerekirse önce yeni kopyayı durdur ve arada oluşan yayınları karşılaştır. Eski verileri doğrulama tamamlanana kadar sakla.

## Coolify olmadan Docker Compose

Yeni bir yerel kurulumda `deploy/postiz.env.example` içindeki değişkenleri Studio ayarlarıyla birlikte kök `.env` dosyasına ekle. Aşağıdaki komutları proje kökünden çalıştır.

```bash
docker compose config --quiet
docker compose up -d --wait
docker compose ps
```

Kök `compose.yaml`, Studio ve Postiz servislerini tek Compose projesinde başlatır. Varsayılan Postiz paneli `127.0.0.1:4007` adresine bağlanır. Sunucuda çalışan bir Caddy için örnek yönlendirme aşağıdaki gibidir.

```caddy
postiz.example.com {
    reverse_proxy 127.0.0.1:4007
}
```

Bu örnek, Caddy’nin doğrudan ana makinede çalıştığını varsayar. `config` çıktısını paylaşırken dikkatli ol. `--quiet` kullanılmazsa sırlar görünebilir.

### Aynı Docker makinesinde mevcut kurulumları birleştirme

Postiz’in etkin Compose proje adını ve bütün kalıcı disklerini envanterle. Çalışan Postiz tanımını `compose.yaml` içinde koru. Ana `.env` dosyasında `COMPOSE_PROJECT_NAME` ile mevcut Postiz projesini seç. Postiz’in alan adını, OAuth ve şifreleme ayarlarını, özel ters vekil yapılandırmasını ve dinamik Temporal ayarlarını koru. Hassas ayarları Git dışında tut.

Studio diskleri farklı bir projedeyse `STUDIO_VOLUME_PROJECT` değerine disklerin mevcut proje önekini yaz ve `STUDIO_EXTERNAL_VOLUMES=true` ayarla. Dört diskin adını `docker volume ls` ile doğrula. `POSTIZ_BASE_URL` yayın defterindeki mevcut adresle bire bir eşleşmeli. `STUDIO_POSTIZ_GC=false` paylaşılan Postiz yüklemeleri için uygun ayardır.

Compose proje adını değiştirirken Postiz disklerini `POSTIZ_VOLUME_PROJECT` ve `POSTIZ_EXTERNAL_VOLUMES=true` ile mevcut öneke bağla. Mevcut Postiz ve Temporal ağlarını `POSTIZ_DATA_NETWORK`, `POSTIZ_TEMPORAL_NETWORK` ve `POSTIZ_EXTERNAL_NETWORKS=true` ile seç. Sakladığın eski konteynerlerin otomatik yeniden başlatmasını kapat.

Önce `docker compose config --quiet` ve `docker compose --dry-run up -d` ile değişiklikleri doğrula. Çalışan tek Studio işçisini durdur, ardından aynı disklerle birleşik projede başlat. Postiz bileşenlerinin yeniden oluşturulması gerekiyorsa yakın yayınları ve geri dönüş yolunu kontrol et. Geçişten önceki ve sonraki gönderi kimliklerini, etkin bağlantıları ve medya erişimini karşılaştır. Aynı diskleri kullanan iki Studio işçisini eşzamanlı çalıştırma.

## İşletim

Bu tek sunuculuk kurulum Postiz, iki PostgreSQL servisi, Redis, Temporal ve Elasticsearch çalıştırır. Veriler Docker’ın adlandırılmış disklerinde tutulur. Postiz ve Temporal’ın yapılandırma dosyaları `deploy/postiz-local/` dizininden bağlanır. Proje adını veya makineyi değiştirmeden önce disk eşlemelerini kontrol et ve veri yedeğini doğrula. `down -v` kalıcı verileri silebilir.

GitHub dağıtımlarında tek etkin yayın işçisi çalıştır. İlk kurulumu ve her sürüm değişikliğini servis sağlık durumları, hesap listesi ve gerçek medya erişimiyle doğrula. Postiz sürümü `v2.26.2` olarak sabitlenmiştir. Güncellemeleri önce yedek üzerinde dene ve dağıttığın Compose dosyasındaki sürümü bilinçli olarak yükselt.

[Postiz kurulum örneği](https://docs.postiz.com/self-host/installation/docker-compose) · [Ortam değişkenleri](https://docs.postiz.com/self-host/configuration/reference) · [Dosya depolama](https://docs.postiz.com/self-host/configuration/uploads) · [YouTube](https://docs.postiz.com/self-host/providers/youtube) · [Facebook](https://docs.postiz.com/self-host/providers/facebook) · [Coolify Compose](https://coolify.io/docs/applications/builds/docker-compose)
