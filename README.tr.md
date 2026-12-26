# Eşzamanlı Rezervasyon Sunucusu

[![Testler](https://github.com/ceylintacr/concurrent-reservation-server/actions/workflows/test.yml/badge.svg)](https://github.com/ceylintacr/concurrent-reservation-server/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-4A6494)
![Bağımlılık](https://img.shields.io/badge/ba%C4%9F%C4%B1ml%C4%B1l%C4%B1k-yok-9C3A50)

[English](README.md) · **Türkçe**

Çok sayıda kişi aynı anda aynı birkaç yeri ayırtmaya çalışırsa ne olur? Bu proje bunu önce simülasyonda adım adım gösteriyor, sonra aynı talepleri gerçek iş parçacıklarıyla çalıştırıyor.

<p align="center"><img src="docs/demo.gif" alt="Simülasyonu oynatma, dört zamanlama politikasını karşılaştırma ve talepleri gerçek iş parçacıklarıyla çalıştırma" width="860"></p>

## Neler yapabiliyorsun

- **Simülasyonu oynatmak.** Herhangi bir milisaniyede hangi işçinin hangi talebi çalıştırdığını, kimin beklediğini ve hangi yerin kimde olduğunu görüyorsun.
- **Kimin önce çalışacağını değiştirmek.** Dört zamanlama politikasından birini seçip işçi sayısını, zaman dilimini ve geçiş süresini ayarlıyorsun.
- **Politikaları karşılaştırmak.** Aynı talepler dördüyle de çalışıyor, kimin sonucunun değiştiği görünüyor.
- **Gerçek iş parçacıkları kullanmak.** Talepler en fazla 16 iş parçacığıyla çalışıyor ve hiçbir yerin iki kişiye verilmediği denetleniyor.
- **Kendi senaryonu denemek.** Metni sayfada düzenleyebilir ya da dosyalarını yükleyebilirsin.

Sayfa Türkçe ve İngilizce, açık ve koyu temayla çalışıyor.

## Politikalar

| | Sıradaki kim |
|---|---|
| İlk gelen (FCFS) | Önce gelen talep |
| En kısa iş (SJF) | İşi en kısa olan talep |
| Öncelik | Rolü en yüksek olan. Bekledikçe öncelik artıyor, kimse sonsuza dek beklemiyor |
| Sırayla (RR) | Herkes sırayla, birer zaman dilimi |

## Çalıştırma

Kurulum gerekmiyor, Python 3.11 veya üstü yeterli.

```bash
python -m reservation_server
```

Ardından http://127.0.0.1:8080 adresini aç. Sayfa olmadan kullanmak için:

```bash
python -m reservation_server samples/basic/start.json samples/basic/requests.jsonl          # simülasyon
python -m reservation_server samples/basic/start.json samples/basic/requests.jsonl --live   # gerçek iş parçacıkları
```

## İş parçacıkları nasıl güvende kalıyor

- Her kullanıcının ve her yerin ayrı bir kilidi var. Birbiriyle ilgisi olmayan talepler birbirini beklemiyor.
- Kilitler hep aynı sırayla alınıyor: önce kullanıcı, sonra ada göre sıralanmış yerler. Aynı yerleri ters sırayla isteyen iki paket birbirini sonsuza dek kilitleyemiyor.
- Talep işini yaparken hiçbir kilit tutulmuyor, yalnızca sonuç yazılırken tutuluyor.
- Her çalıştırmadan sonra günlük tek tek yeniden işleniyor ve bütün sonuçların aynı çıkması gerekiyor.

## Klasörler

```
├── reservation_server/
│   ├── simulation.py   zamanı ilerletip sıradaki talebi seçiyor
│   ├── rules.py        kim rezervasyon, iptal ve paket yapabilir
│   ├── live.py         aynı kurallar, gerçek iş parçacıkları ve kilitlerle
│   ├── models.py       senaryo dosyalarını okuyor
│   ├── web.py          sayfayı ve JSON uçlarını sunuyor
│   └── static/         sayfa, sade HTML, CSS ve JavaScript
├── samples/            beklenen sonuçlarıyla dört senaryo
└── tests/
```

Bir senaryo iki dosyadan oluşuyor: `start.json` ayarları, kaynakları ve kullanıcıları, `requests.jsonl` her satırda bir talebi tutuyor.

## Testler

```bash
python -m unittest discover tests
```

Testler her örneği beklenen sonuçlarıyla karşılaştırıyor, 12 iş parçacığını aynı yerler için 200 kez yarıştırıyor ve değiştirilmiş bir günlüğün yakalandığını denetliyor.

## Lisans

[MIT](LICENSE). [Outfit](https://github.com/Outfitio/Outfit-Fonts) yazı tipi SIL Open Font License ile dağıtılıyor.
