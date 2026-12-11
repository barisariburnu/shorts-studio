# Codex ile çalışma

Codex CLI ana imajda kurulur. Sunucunun işletim sistemindeki Codex yapılandırması kullanılmaz. Görev sahibi `python -m engine.worker` komutudur. Windows Görev Zamanlayıcı, cron veya ikinci bir Codex otomasyonu oluşturma.

Yerel Codex projesine paketin açıldığı kökü ekle. İlk görev olarak aşağıdaki metni kullanabilirsin.

> AGENTS.md, README.md ve BASLA.md dosyalarını oku. Bu yeni ve özel Shorts Studio deposunda beş kanalın kabul testlerini çalıştır. Docker varsa iki Compose tanımını doğrula, imajları derle ve yalnız STUDIO_LIVE=false ile dene. Eski kanal kuyruğunun daha yeni anlık görüntüsü varsa tools/stage.py ile yalnız temp dizininde fark hazırla. Hesaplara istek gönderme, içerik yayımlama, gerçek ses üretme, GitHub'a gönderme ve sunucu görevlerini değiştirme. Yayın hesabı veya anahtar değerlerini yazdırmadan eksikleri Türkçe raporla. Kullanıcı uygun ortamda geçişi başlattığında BASLA.md sırasını izle.

## Metin üretimi

`engine/editor.py`, Codex CLI ile boş bir çalışma dizininde, araç kullanmadan ve belirli bir JSON şemasıyla çalışır. Gönderi anahtarları alt sürece aktarılmaz. `gpt-6.2-sol` ve `high` kullanılır. Hesap erişimi bir defalık doğrulama sırasında kontrol edilir. [Codex CLI](https://developers.openai.com/codex/noninteractive/) oturumu süresi dolarsa kullanıcı tarafından yenilenmesi gerekir.

Mevcut metinler kullanılabilirken her işte Codex isteği gönderilmez. Daybreak Prayer için İncil kaynağı, Ayetlerden Hikayeler için ayrı Türkçe Kur’an kaynağı kullanılır. MatchdayArcade ve ReturnReplay sayısal verilere dayalıdır. Şablonlar, kaynak listeleri ve görsel motorlar Git değişikliğidir. Günlük üretim kendi kaynak kodunu değiştirmez.

