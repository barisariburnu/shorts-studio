# Dosya ömrü

Studio kalıcı video arşivi oluşturmaz. Bekleyen ham medya ve son MP4 sıradaki işlemin güvenli tamamlanması için geçici olarak disk üzerinde kalır. Bekleyen bir iş sürerken bir servis yeniden başlatılırsa aynı kimlikle devam eder.

| Veri | Ömür |
|---|---|
| İngilizce kanalların MP4, ses, SRT, kapak ve geçici üretim dosyaları | İki hedef doğrulanınca kaldırılır. Bir ses başka işte gerekiyorsa son kullanım beklenir. |
| Türkçe kıssa, grafik ve maç dosyaları | Üç hedefte doğrulanan işin kendi geçici dizini kaldırılır. Ayrı bir maç videosu arşivi tutulmaz. |
| İş numarası, saat, hedef, URL, kaynak kimliği, harcama ve tekrar engeli | Sunucu geçişinde korunan yayın defterinde tutulur. |
| Arşive dahil 60 özgün metin, 25 Türkçe özet, müzik ve ortam sesleri, yazı tipleri ve üretim motorları | Bir sonraki üretim için Git kaynaklarıdır. |
| Geçişin temp dizini | Başarılı içe aktarımdan sonra kullanıcı temizleyebilir. Git ve Docker bağlamına alınmaz. |

Temizlik tüm gerekli hesaplara ait sağlayıcı durumlarını ve yayın bağlantılarını bekler. Onayı belirsiz, hata almış veya kısmen teslim edilen işler korunur. Yayın saati kaçan ve hiçbir platforma yollanmamış veri videoları ile Türkçe işler üretim sırasından çıkarılır ve yerel çalışma dizini temizlenir. Yarım kalmış harici yüklemeler farklı bir inceleme gerektirebilir.

## Postiz’in ayrı tuttuğu MP4

**Mevcut, paylaşımlı veya harici Postiz** kullanılıyorsa Studio sadece kendi diskini temizler. Postiz’in [genel API dizininde](https://docs.postiz.com/llms.txt) tek bir medya dosyasını fiziksel olarak silmek için belgelenmiş bir uç nokta yok. Gönderi silme uç noktası bu iş için kullanılmaz. R2, S3, başka sunucu, mevcut ortak arşiv ve yedekler otomatik silme kapsamı dışındadır.

**Tam pakette yalnızca Studio’ya ayrılmış Postiz** kullanılıyorsa Coolify’da `STUDIO_POSTIZ_GC=true` ayarını ilk canlı üretimden önce aç. Dosyaları başka gönderi, kampanya, web sitesi veya plan için tekrar kullanmıyor olmalısın. Bir başkasının aynı dosyayı Postiz arayüzünde yeniden kullanması izlenemez. Ortak kullanım varsa bu ayarı kapalı bırak. Devreye alındıktan sonraki uygun yüklemeler takip edilir. Önceki medya arşivi geriye dönük taranmaz.

1. Studio başarılı yüklemenin boyutunu ve SHA-256 özetini o bölüme bağlar. Bekleyen başka bir Studio işinde aynı dosyaya referans varsa silme isteği oluşturmaz.
2. Tüm yayınlar doğrulanınca Studio kendi dosyalarını temizler. Ayrı, küçük bir kayıtla `postiz-cleaner` servisine ilgili MP4’ün yolu, boyutu, özeti ve en erken silme zamanını iletir. Studio, Postiz’in yükleme klasörünü doğrudan görmez.
3. Temizleyici saatte bir çalışır. **Son onaydan en az 24 saat sonra** doğrulanan tekil yerel MP4’ü kaldırabilir. Sunucu çalışıyorsa normal bekleme 24–25 saattir. Yalnızca tanınan tarihli yükleme yolunu ve SHA-256 ile boyutu eşleşen dosyayı kabul eder. Tanınmayan ad, değişmiş dosya, dönüştürülmüş video, bağlantı veya izin problemi durumunda dosya korunur. Toplamları temizleyicinin Coolify loglarında `deleted`, `pending`, `missing` ve `skipped` alanlarında görebilirsin.
4. Temizleyici Postiz veritabanını ve yayınları değiştirmez. Medya listesinde kaydı veya artık açılmayan bir önizleme kalabilir. Temizlenen bir dosyayla eski bir gönderiyi tekrar planlayamazsın. YouTube ve Facebook üzerindeki gönderiler korunur. [Postiz medya arşivi bilgisi](https://docs.postiz.com/general/media-library) bu nedenle yeniden kullanım öncesinde dosyaların kontrolünü önerir.

Temizleyici ayrı bir konteynerde, ağ bağlantısı olmadan ve sadece yükleme ile temizlik kayıt disklerine erişerek çalışır. Farklı sahiplerdeki dosyaları okuyup silebilmesi için bu servise `DAC_OVERRIDE` yeteneği verilmiştir. Ana makinenin kök dizinini veya Docker soketini bağlama. Harici Postiz seçeneği temizleyici servisini içermez.

## Disk sınırları ve arıza durumu

- Her yeni üretimden önce en az 512 MiB boş alan aranır. Eşik altındayken yeni video üretimi durur. Etkin hedeflerin yayın onaylarını kontrol etme ve temizleme işlemi sürebilir. Tamamen dolu disklerde veri yazmak ve SQLite alanını geri kazanmak için ayrıca boş alan gerekir.
- Bir kanalda en az yedi bölümün hedeflerinden biri 24 saatten fazla gecikirse yeni bölüm üretimi bekler. Sıradaki kayıtlar silinmez. `python studio.py status` ve Postiz’den ilgili hedefleri kontrol et. Başarısız bir gönderi için doğrulanmamış başarı kaydı oluşturma. Hesap izni ve dosya erişimi gibi sorunu gider. Hedefte başarısız işaretlenmiş kayıtlar otomatik olarak tekrar gönderilmez. Postiz’de aynı gönderi kimliğiyle sonradan başarıya ulaşan yayınlar tekrar sorgulanır.
- Her Studio günlük dosyası yaklaşık 2 MB ile sınırlandırılır. Üç eski dosya tutulur. Docker günlükleri de servis başına döndürülür. GitHub dağıtımları geride eski imajlar ve derleme önbelleği bırakabilir. Coolify’ın sunucu disk izleme ve kullanılmayan imaj temizleme ayarlarını ayrıca kontrol et. Kullanımdaki veya yedek amaçlı diskleri genel temizliğe dahil etme.
- Veritabanları, eski yedekler, başarısız yükleme artıkları, ayrı oluşturulmuş bağımsız önizlemeler ve Codex’in kendi oturum dosyaları bu işlemle sınırlanmaz. Sunucu için düşük alan bildirimi kullan. Klasör yaşıyla toplu silme veya `docker compose down -v` uygulama.
