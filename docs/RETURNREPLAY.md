# ReturnReplay

[Özgün kanal markası](../brand-assets/profiles.md#returnreplay) ve [grafik kaynakları](../renderer/returnreplay/) Studio içinde saklanır. Linux çizim servisi özgün System.Drawing şablonunu Mono ile çalıştırır ve Segoe UI yerine Liberation Sans kullanır.

İlk kurulumda Türkiye saatiyle 11.30 ve 19.30’da üretime başlanır. Aynı gün en fazla iki farklı karşılaştırma, 12.00 ve 20.00’de yayımlanır. [Haftalık görev](HAFTALIK.md) yayın saatlerini değiştirdiğinde yarım saatlik hazırlık aralığı korunur. Akşam seçiminde önce öğlen kullanılmayan veri sağlayıcıları taranır. Yeterli veri bulunamazsa aynı sağlayıcının farklı bir çifti denenebilir. Geçerli bir çift yoksa o saat boş kalır. Her iki varlığın da kısa adı, tam dönemi ve ilk ortak aydaki 100 bazını doğrulayan İngilizce metin hazırlanır. Grafik 58 saniye sürer ve son kare 2,5 saniye ekranda kalır. Altın ve mor çizgiler, merkez filigranı, tarihli not ve son fark özgün grafik düzeninde gösterilir. Anlatıcısız videoda kanal sahibinin ticari kullanımı onayladığı [özgün stereo fon müziği](../assets/returnreplay/background-music.m4a) kullanılır.

## Veri kapsamı

`channels/returnreplay/sources.json` varsayılan olarak `["ecb", "bls"]` içerir. Binance Vision, türetilen grafikler dahil ticari kullanım için ayrı lisans gerektirir. Üretimde Binance’i etkinleştirmeden önce lisansı doğrula. [Binance Vision koşulları](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)

- [Binance Spot aylık kapanışları](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints) için BTC, ETH, SOL, XRP, ADA, BNB, DOGE, AVAX, LTC, LINK, DOT ve BCH tanımlıdır. İki ürünün de kotasyonu USDT’dir. `data-api.binance.vision` üzerinden yalnızca herkese açık fiyat verisi okunur. Emir gönderilmez. UTC ayının son milisaniyesi ve seri sürekliliği doğrulanır. Devam eden ay hesaba katılmaz. Önceden işlenen BTC–ETH gibi çiftler geçmişten elenir.
- BLS, 16 gıda kalemi için son on takvim yılının düzeltilmemiş ABD şehir ortalamalarını sağlar. İki seri aynı referans ayı üzerinden karşılaştırılır. Veri, anahtar gerektirmeyen tek toplu sorguyla alınır. [BLS Public Data API v1](https://www.bls.gov/developers/api_signature.htm) · [Ürün kodları ve ölçü birimleri](https://download.bls.gov/pub/time.series/ap/ap.item)
- [Avrupa Merkez Bankası döviz arşivinden](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) 26 para birimi seçilebilir. Her ayın son ortak gözlem gününde ABD doları / avro kuru, diğer para biriminin avro karşısındaki seviyesine bölünür. Avro için payda 1’dir.
- Takvim günleri arasında kaynak önceliği dönüşümlüdür. Veri kaynağı erişilemezse diğer kaynak denenir. Aynı kaynaktaki adayların son iki ortak tamamlanmış aydaki yüzdesel hareketleri karşılaştırılır. Değişimleri en fazla ayrışan kullanılmamış çift seçilir. Bu seçim kuralı haber veya Google Trends taraması yapmaz. Emtia spot ve ETF verileri bu sürümün otomatik havuzunda yer almıyor.
- En az 36 ortak ay ve dönem boyunca en az %94 kapsam aranır. Binance ve ECB'de önceki ay, BLS'de en fazla iki ay gerideki dönem kullanılır. Eksik ayların üstü çizgiyle birleştirilmez. Veriler faiz, temettü veya toplam yatırım getirisi içermez.
- Varlık sırasını ters çevirmek ya da zamanı değiştirmek yeni yayın hakkı sağlamaz. Her çift bir kez kullanılabilir. Havuz tükenince yeni bir veri kaynağı veya yeni kalemler gerekir.

## İş dosyaları

`series.json` iş dizinine yazılır. Sırasıyla gözlem tarihi veya referans ayı, ilk aydan itibaren geçen ay sayısı, iki özgün fiyat ve 100 bazında iki seri `rows` alanındadır. İş yeniden başladığında eşleşen veri dosyası kullanılır. Başlık, açıklama ve kaynaklar bu kayda bağlıdır. Canlı üretim internete erişim gerektirir. Ek API anahtarı gerekmez.

`python -m unittest tests.test_returnreplay -v` komutu yerel örneklerle ay ve para birimi eşleştirmesini, tekrar engelini, güncellik koşulunu ve dış veri hatalarını sınar. Haricî servislere bağlanmaz.

