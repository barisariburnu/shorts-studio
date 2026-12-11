# Sunucu değişikliği

Aynı Git sürümünden dağıtım yapın. Çalışan kurulumdaki kanal listesi, hesap kimlikleri, Postiz şifreleme anahtarları ve diğer sırlar yeni makinede aynı değerlerle tanımlanmalı. Git bunları ve iş durumunu taşımaz. Araç yalnızca mevcut **Shorts Studio Docker kurulumu** içindir. İlk Kanal Atölyesi geçişini bu komutlarla yapmayın.

## Kapsam

- Her iki makinede Linux Docker, Docker Compose v2, Python 3.10+ ve GnuPG 2.2+ gerekir. Komutları depo kökünde Docker erişimi olan kullanıcıyla çalıştırın. Konteynerlere Docker soketi bağlanmaz.
- Standart kurulumda Studio iş defteri ve bekleyen üretimler, Codex oturumu ve iki render diski taşınır. Harici Postiz kullanıyorsanız aynı örneğe bağlanın. Onu da taşımak gerekiyorsa kendi yedekleme prosedürünü ayrıca uygulayın.
- Tam kurulumda aynı Compose projesinin Postiz yapılandırması, bekleyen yüklemeleri, makbuzları, iki PostgreSQL verisi, Redis ve Elasticsearch diskleri de taşınır. Bunlar fiziksel kopyalardır. Aynı işletim sistemi mimarisi ve aynı imaj sürümleri gereklidir. Taşımayla yükseltmeyi birleştirmeyin.
- Yedek çalışma anının kopyasıdır. Henüz sonuçlanmamış videoları ve hassas oturum verilerini içerebilir. Geçiş doğrulanınca geçici kopyaları güvenli konumdan kaldırın. Git’e anahtar, yedek ve ortam dosyası eklemeyin.

## Kaynak

Otomatik yeniden dağıtımı bakım süresince duraklatın. Gerçek proje adını `docker compose ls` çıktısından belirleyin. Çalışan uygulamanın `compose.yaml` dosyasını ve ortam değişkenlerini kullanın. Özel proje adı için Docker Compose ve `tools/transfer.py` `-p proje-adi` kabul eder. `COMPOSE_PROJECT_NAME` de kullanılabilir.

Yerel Postiz bileşeni ana makineden yapılandırma dosyaları bağlıyorsa `tools/transfer.py` bu kurulumu taşımaz. Bu dosyaları ve Postiz’i [Postiz taşıma adımlarıyla](POSTIZ_SERVER.md) ayrıca taşıyın.

```bash
mkdir -m 700 -p "$HOME/studio-transfer" "$HOME/studio-keys"
docker compose stop
python3 tools/transfer.py backup "$HOME/studio-transfer/copy-01" --key "$HOME/studio-keys/copy-01.key"
```

Her yedekte yeni bir klasör adı kullanın. Araç ilk çalışmada ayrı bir rastgele anahtar dosyası üretir. İçeriği şifrelenmiş klasör ile anahtarı güvenilir ve ayrı kanallardan hedefe aktarın. Anahtarın izinleri 600 olmalı. Kaynağı kapalı tutun ve aynı Postiz kuyruğunu iki makinede çalıştırmayın. `docker compose down -v` verileri siler, kullanmayın.

## Hedef

İlk dağıtımı `STUDIO_LIVE=false` ile hazırlayın. Boş diskler için yeni bir proje adı seçebilirsiniz. Önceden çalışan projeyi hedef olarak kullanmayın. Coolify otomatik başlatıyorsa ilk kurulumda aynı proje adı ve dosyayla Compose üzerinden yalnızca oluşturma adımını uygulayın.

```bash
export STUDIO_LIVE=false
docker compose create --build
python3 tools/transfer.py restore "$HOME/studio-transfer/copy-01" --key "$HOME/studio-keys/copy-01.key"
```

Araç proje adından bağımsız olarak her diski servis ve bağlandığı yolla eşleştirir. Gerçek Docker bağlantılarını, çalışan servisleri, bütünlük özetlerini ve hedeflerin boşluğunu yazma öncesinde kontrol eder. Bind mount içeren veya birebir eşleşmeyen tanımlarda durur. Hata halinde servisleri açmayın. Yarım kalan hedefin üzerine yazılmaz. Tekrar denemek için yeni, boş bir proje kullanın.

Üretimi başlatmadan önce eski sunucunun kapalı olduğunu ve Postiz alan adı, sırları ve hesaplarının eşleştiğini kontrol edin. Tam kurulumda **Postiz başlar başlamaz önceden planlanmış yayınları işleyebilir**. Studio'nun kapalı yayın ayarı Postiz'in mevcut takvimini durdurmaz. Önce kapalı yayın modunda doğrulayın.

```bash
docker compose up -d
docker compose ps
docker compose exec -T studio python studio.py status
docker compose exec -T studio codex login status
```

Bekleyen işlerin, önceki kimliklerin ve hesapların eşleştiğini doğrulayın. Gerekirse oturumu yenileyin. Sonra hedefte canlı ayarı ve normal dağıtım akışını etkinleştirin. Geri dönüşte yeni sistemi durdurun ve arada işlenen yayınları eski durumla uzlaştırın.

