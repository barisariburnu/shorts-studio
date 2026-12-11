# Haftalık yayın saati analizi

Docker’daki `studio` servisi açık ve canlı çalışırken, kendi zamanlayıcısı içinde ayrı bir analiz işlemi yürütür. Üretim ve planlama işlemleri analitik sorgularını beklemez. Pazartesi 04.15 TSİ’de haftalık değerlendirme zamanı gelir. İlk uygun turda etkin kanallar ayrı ayrı değerlendirilir. Birkaç hafta kapalı kalan makine açılırsa sadece son vadesi gelmiş değerlendirmeyi çalıştırır. Sonuçlar UTC zaman damgalarıyla kalıcı diskte tutulur. Haftalık karar günü İstanbul’a göre, değerlendirme saatleri kanalın kendi saat dilimine göre hesaplanır.

## Veriler

- Postiz gönderi istatistiklerinden son 48 saatte yayımlanmış en yeni doğrulanmış video için kanal ve platform başına saatte en fazla bir sayaç okuması yapılır. Günlük ve saatlik ölçüm istekleri ayrıdır. Yayın anahtarları ve ham yanıtlar saat dosyasına yazılmaz. [Postiz gönderi istatistikleri](https://docs.postiz.com/public-api/analytics/post)
- Aynı video ve aynı sayaçta, art arda gelen saatlerde iki kez pozitif fark oluşması gerekir. Okumalar arasında 50–70 dakika olmalıdır. Saat dilimi aralığın orta noktasından hesaplanır. Günlük toplu artışlar, değişen videolar, geriye giden sayaçlar ve eksik saatler karşılaştırılmaz. Aynı gün ve saatteki değerler tek medyana indirilir. Saatlik pencere 28 gündür.
- Saatlik artış, sağlayıcıya yansıyan izlenmelerin yaklaşık zamanıdır. Platformdaki tüm takipçilerin etkin olduğu saatleri veya izleyicilerin giriş zamanlarını doğrudan göstermez. Önbellek, gecikme, en yeni videonun yaşı ve konunun popülerliği sonuçları etkileyebilir.
- Yayından yaklaşık yedi gün sonra orijinal plan saatine bağlı bir ölçüm daha alınır. Her yayın saatinin yedi günlük başarısı son 28 uygun gün için hesaplanır. Öncelik sırasıyla izlenme dakikası, etkileşimli izlenme, izlenme ve oynatmadır. Meta’daki ömür boyu sayaçlar o anda okunur. Platformlardan gelen sayılar birbirine eklenmez. Geçersiz veya erişilemeyen değerler sıfır sayılmaz.
- Ölçümler bağlantı türüne, Postiz bağlantısının izinlerine ve kullanılan sürüme bağlıdır. [Postiz ölçümleri](https://docs.postiz.com/general/analytics)

## Saatlerin değişmesi

1. Her aday saatte aynı platform ve ölçüm türü için en az dört farklı gün aranır. Önce videoların olgunlaşmış yedi günlük sonuçları karşılaştırılır. Karşılaştırılabilecek iki yayın saati yoksa uygun saatlik sayaç artışlarına bakılır.
2. Yeni saatin medyanı, mevcut saate en yakın gözlemin medyanını en az yüzde 20 geçmelidir. Sabit saatlerde haftalık en fazla 30 dakika, ilk takvime göre toplam en fazla iki saat kaydırma yapılır. En az dört saatlik aralığı ihlal eden öneriler uygulanmaz. Ölçüm yoksa rastgele saat denenmez.
3. The Second Reply, Daybreak Prayer, Ayetlerden Hikayeler ve ReturnReplay ortak saat kullanır. Ortak saat değişikliği için kullanılabilir platformların çoğunluğu aynı yönü desteklemelidir. Ters yönde oy varsa saat korunur. Bir platformun verisi tek başına yeterliyse diğerleri veri yokluğundan aleyhte sayılmaz.
4. MatchdayArcade için analiz sonuçları kaydedilir. [Fikstür takvimi](MATCHDAY.md) 11.00 TSİ’den itibaren 15 dakikalık aralıkları kullanır.
5. Hesaplanmış saatler yalnızca **yeni işlere** uygulanır. İletilmiş planlar ve sıradaki işler yeniden yazılmaz. İki saatlik ve yarım saatlik üretim payları korunur. Video adedi, ses bütçesi ve hesap izinleri görev tarafından değiştirilemez.

Bu eşikler projenin başlangıç ayarlarıdır. Görüntülenme artışını garanti etmez. Film kalitesi, gündem ve fikstür gibi etkenlerin etkisini ayıran kontrollü bir deney yapılmış sayılmaz.

## Denetim

`python studio.py weekly` en son kararı, `python studio.py performance` yedi günlük sonuçları gösterir. İki komut da salt okunurdur. Zamanlayıcı için yeniden komut vermek gerekmez. Git dosyaları değişmez.

`var/channels/<kanal>/weekly.json` son kararın saatlerini, oyları, kullanılan medyanları ve son 12 kararın kısa geçmişini içerir. `hourly.json` son 28 günün sayaç örneklerini tutar. `measurements.json` yedi günlük ölçüm kayıtlarını taşır. Silinen videoların görüntü veya ses dosyaları analize gerekmez. Takvim veya saat dilimi kodda değişmişse eski ayarlama kullanılmaz. Aynı kalıcı Studio diskini taşıdığında haftalık kararlar da taşınır.
