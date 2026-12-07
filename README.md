# OrtoLab

OrtoLab, DICOM deneylerini yüklemek, paylaşmak, ölçümleri incelemek ve PDF raporu almak için React, Python/FastAPI ve PostgreSQL kullanır.

## Yerel çalıştırma

Python 3.12+, Node.js 22.12+ ve PostgreSQL sunucu araçları gerekir. Node.js, React’i derler ve yerel başlatıcıyı çalıştırır.

```powershell
npm run setup
npm run dev
```

Uygulama [127.0.0.1:4173](http://127.0.0.1:4173/) adresinde açılır. **Giriş yap** ekranından e-posta ve parola ile kalıcı bir hesap oluşturabilirsin.

Yerel başlatıcı, PostgreSQL araçlarını Windows’ta kurulum klasöründen, diğer sistemlerde komut yolundan bulur. Gerekirse `PG_BIN` ile araçların dizinini ve `ORTOLAB_PYTHON` ile Python yürütülebilir dosyasını seç. Veritabanı ve yüklenen dosyalar `.local` altında tutulur. Başlatıcı mevcut deneyleri aynı veritabanından okur ve eski özel dosyaları yerinde şifreler. Eski hesapların parola özeti, ilk başarılı girişte Argon2id biçimine yükseltilir.

React’i ayrı bir geliştirme sunucusunda çalıştırmak için `npm --prefix arayuz run dev` kullan. Vite, API çağrılarını varsayılan olarak 4173 numaralı porta yönlendirir.

### Yerel örnek vaka

Git deposu uygulama kaynaklarını ve veritabanı şemasını içerir. 002 vakasının görselleri, ölçümleri ve kaynak belgeleri yerel çalışma klasöründe saklanır.

Orijinal örnek setiyle çalışmak için `ornek-vaka.sql` dosyasını proje köküne, röntgeni, maskeleri ve noktaları `arayuz/public/ornek/` altına, ölçüm belgesinin PNG çizimlerini `arayuz/public/olcum-belgesi/` altına yerleştir. `npm run dev` başlatıldığında **Örnek sonucu aç** hazır olur. Çizimler mevcutsa PDF ölçüm tablosuna referans sayfaları eklenir.

## Deney akışı

- DICOM Part 10 görüntüsünü ve ayak tarafını ekle. Yükleme sınırı dosya başına 64 MiB’dir. Model ayarlıysa iş kuyruğa alınır. Yerel örnek seti kuruluysa, model beklenirken sonuç ekranı etiketli örnek görüntüyü gösterir.
- Deney sahibi, kayıtlı bir e-posta adresine görüntüleme erişimi verebilir. Geri bildirim, düzeltme, rapor oluşturma, DICOM indirme ve sonuç indirme izinleri ayrı seçeneklerdir.
- Bir düzeltme kendi analiz sürümünü oluşturur. Rapor seçilen sürümün ölçümlerini saklar. 002 örnek raporunda kaynak belgedeki referans değerler kullanılır.
- PDF’yi sunucu üretir. Açı eşikleri ve örnek çizimler `ölçümlrt.docx` dosyasından, 002 ölçümleri `chatgpt son konusma.docx` dosyasından gelir.

## Model servisi

`.env` içinde `MODEL_URL` ayarlandığında backend kayıtlı DICOM’u ve tarafı bu adrese gönderir. İsteğe bağlı `MODEL_TOKEN` değeri Bearer kimlik bilgisi olarak iletilir.

İstek, `dicom` dosya alanı ve `side` metin alanıyla bir `multipart/form-data` POST isteğidir. `side` değeri `left` veya `right` olur.

| Yanıt alanı | Beklenen değer |
| --- | --- |
| `modelVersion` | Model sürüm adı |
| `preview` | 512 × 512 PNG veya JPEG, düz base64 |
| `masks` | `t`, `c`, `m1`, `m5`, `n` anahtarlarıyla 512 × 512 siyah-beyaz PNG veya JPEG, düz base64 |
| `points` | Aşağıdaki 12 anahtarın her biri için `{ "x": sayı, "y": sayı }` |

Nokta anahtarları `pt1`–`pt4`, `pmo1`–`pmo4`, `pc1`, `pc2`, `pms1`, `pms2`. Noktalar önizlemenin piksel koordinatlarında, sol üst başlangıca göre 0–511 aralığında olmalıdır. API aynı noktalarla açıları hesaplar.

## Güvenlik

- React, statik istemci paketi olarak servis edilir. React Server Components ve Next.js projede bulunmaz. React2Shell, React’in sunucu bileşenleri katmanını etkiler. [React güvenlik duyurusu](https://react.dev/blog/2025/12/03/critical-security-vulnerability-in-react-server-components)
- API, PostgreSQL’e Psycopg üzerinden parametreli sorgular gönderir. `DATABASE_URL` sınırlı uygulama rolünü, `DATABASE_ADMIN_URL` şema geçişleri için ayrı rolü kullanır. Deney sahibi ve paylaşım izinleri API’de her işlem için kontrol edilir.
- Parolalar Argon2id ile saklanır. Oturum çerezleri `HttpOnly` ve `SameSite=Strict` kullanır. Üretim çerezi ayrıca `Secure` kullanır. Giriş denemeleri, eşzamanlı yüklemeler ve rapor üretimi sınırlanır. İçerik güvenliği politikası, istek kaynağı kontrolü ve API yanıtlarında `no-store` uygulanır.
- DICOM, model görselleri ve üretilen PDF’ler AES-256-GCM ile şifrelenir. Özel dosyalar statik dizinin dışında tutulur. Üretimde klasördeki örnek radyografi ve açı çizimlerini de yalnızca giriş yapan kullanıcılar açabilir. DICOM yükleme sırasında bellekte işlenir. Uygulama DICOM başlığını doğrular ve dosyayı model servisine iletir. Bütün veri kümesini sıkıştıran DICOM Deflated aktarım biçimi yüklemeye kapalıdır.
- Sunucu, oturum açma, paylaşım, DICOM yükleme ve indirme ile PDF indirme olaylarını kaydeder. Bu kayıtlarda parola, oturum anahtarı veya görüntü içeriği yer almaz.

## Üretim kurulumu

1. PostgreSQL’de OrtoLab için bir veritabanı ayır. `.env.example` üzerinden `DATABASE_URL` ve `DATABASE_ADMIN_URL` değerlerini iki ayrı rolle ayarla. Geçiş rolü şema sahibi olmalı. Sınırlı rol önceden oluşturulabilir veya yetkili geçiş komutu tarafından oluşturulur. Uzak PostgreSQL bağlantısında `sslmode=verify-full` ve uygun CA sertifikası kullan.
2. `APP_ENV=production` ve `APP_ORIGIN=https://...` değerlerini ayarla. `APP_STORAGE_KEY` için Base64 kodlu 32 baytlık rastgele bir anahtarı dosyalardan ayrı sakla. Daha önce şifrelenen dosyaları taşırken bu dosyaların anahtarını kullan. Veri ve anahtar yedeklerini ayrı koru. PostgreSQL birimi ve yedekleri için de altyapı şifrelemesi kullan.
3. `npm run setup`, `npm run db:migrate` ve `npm run build` komutlarını çalıştır. Şema geçişi tamamlandığında `DATABASE_ADMIN_URL` değerini uygulamanın ortamından kaldır. Express sürümünden şifresiz özel dosya taşıyorsan API’yi başlatmadan proje dizininde `python -m backend.storage` komutunu sanal ortamın Python’u ile çalıştır.
4. HTTPS sonlandıran ters vekili yapılandır. Vekil, istemciden gelen iletilmiş başlıkların üzerine kendi `X-Forwarded-Proto` ve `X-Forwarded-For` değerlerini yazmalı ve uygulamanın alan adını `Host` üzerinden iletmeli. `APP_TRUSTED_PROXY_IP`, bu vekilin uygulamaya bağlandığı IP’dir ve varsayılanı `127.0.0.1`’dir. API portunu vekil dışında erişime kapat. İstek boyutu, bağlantı zaman aşımı ve trafik limitlerini vekilde de uygula. Ardından `npm start` ile API’yi başlat.
5. Üretimde demo ve açık hesap kaydı kapalıdır. Kimliği doğrulanmış kullanıcı için sanal ortamda `python -m backend.accounts --email kullanici@example.org --name "Ad Soyad"` çalıştır. Bu komut parolayı terminalde gizli olarak ister.

Model uç noktası orijinal DICOM’u aldığından `MODEL_URL` değerini kurumun yetkilendirdiği servise bağla. Gerçek hasta verileri için üretim altyapısı, kullanıcı erişimleri ve log saklama politikası ayrıca değerlendirilmelidir.

## Doğrulama

Yerel proje çalışırken `npm test` kullan. Test geçici bir PostgreSQL veritabanı ve sentetik görüntülerle oturumları, istek kaynağı ve boyut kontrollerini, giriş hız sınırını, paylaşım izinlerini, şifreli DICOM akışını, model yanıtını, düzeltme geçmişini ve PDF indirmeyi sınar. Paket denetimi için `npm --prefix arayuz audit` ve `pip-audit -r backend/requirements.txt` çalıştırılabilir.
