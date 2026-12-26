import copy
import unittest
from pathlib import Path

from reservation_server import (
    baslangic_oku,
    talepleri_oku,
    simulasyon_calistir,
    canli_mod_calistir,
    gunluk_tutarliligi_denetle,
    simulasyon_jsonl_olustur,
)

ORNEKLER = Path(__file__).resolve().parent.parent / "samples"


class RezervasyonSunucusuTestleri(unittest.TestCase):
    def setUp(self) -> None:
        self.ayarlar = baslangic_oku(str(ORNEKLER / "basic/start.json"))
        self.talepler = talepleri_oku(str(ORNEKLER / "basic/requests.jsonl"))

    def test_ornek_senaryo_rr_birebir(self) -> None:
        """RR örnek senaryosunu tüm alanlarıyla birebir doğrular."""
        sonuc = simulasyon_calistir(self.ayarlar, self.talepler, detayli_gecmis=True)
        ozet = sonuc["ozet"]

        self.assertEqual(ozet["toplam_sure_ms"], 105)
        self.assertEqual(ozet["toplam_bekleme_ms"], 225)
        self.assertEqual(ozet["en_uzun_bekleme_ms"], 55)
        self.assertEqual(ozet["baglam_degisimi"], 9)
        self.assertEqual(ozet["tamam"], 5)
        self.assertEqual(ozet["red"], 3)

        beklenen = {
            1: {"no": 1, "isci": 2, "baslama_ms": 0, "bitis_ms": 105, "bekleme_ms": 55, "durum": "TAMAM"},
            2: {"no": 2, "isci": 2, "baslama_ms": 0, "bitis_ms": 20, "bekleme_ms": 0, "durum": "TAMAM"},
            3: {"no": 3, "isci": 2, "baslama_ms": 25, "bitis_ms": 90, "bekleme_ms": 50, "durum": "RED", "kod": "SLOT_DOLU"},
            4: {"no": 4, "isci": 2, "baslama_ms": 25, "bitis_ms": 35, "bekleme_ms": 10, "durum": "TAMAM"},
            5: {"no": 5, "isci": 1, "baslama_ms": 50, "bitis_ms": 60, "bekleme_ms": 20, "durum": "RED", "kod": "KOTA_DOLU"},
            6: {"no": 6, "isci": 1, "baslama_ms": 65, "bitis_ms": 75, "bekleme_ms": 30, "durum": "RED", "kod": "KOTA_DOLU"},
            7: {"no": 7, "isci": 2, "baslama_ms": 65, "bitis_ms": 75, "bekleme_ms": 25, "durum": "TAMAM"},
            8: {"no": 8, "isci": 1, "baslama_ms": 80, "bitis_ms": 100, "bekleme_ms": 35, "durum": "TAMAM"},
        }

        for satir in sonuc["sonuclar"]:
            self.assertEqual(satir, beklenen[satir["no"]])

    def test_dort_politika_karsilastirma_tablosu(self) -> None:
        """Dört politikanın karşılaştırma tablosunu bilinen sonuçlarla doğrular."""
        beklenen_bekleme = {"FCFS": 195, "SJF": 140, "ONCELIK": 210, "RR": 225}
        beklenen_durumlar = {
            "FCFS": {1: "SLOT_DOLU", 3: "TAMAM", 4: "SLOT_DOLU", 5: "TAMAM"},
            "SJF": {1: "SLOT_DOLU", 3: "SLOT_DOLU", 4: "TAMAM", 5: "KOTA_DOLU"},
            "ONCELIK": {1: "SLOT_DOLU", 3: "TAMAM", 4: "SLOT_DOLU", 5: "TAMAM"},
            "RR": {1: "TAMAM", 3: "SLOT_DOLU", 4: "TAMAM", 5: "KOTA_DOLU"},
        }

        for pol in ["FCFS", "SJF", "ONCELIK", "RR"]:
            ayarlar_kopya = copy.deepcopy(self.ayarlar)
            ayarlar_kopya.politika = pol
            res = simulasyon_calistir(ayarlar_kopya, self.talepler)
            self.assertEqual(res["ozet"]["toplam_bekleme_ms"], beklenen_bekleme[pol])

            sonuc_harita = {s["no"]: s for s in res["sonuclar"]}
            for t_no, beklenen_deger in beklenen_durumlar[pol].items():
                s = sonuc_harita[t_no]
                gercek = s["durum"] if s["durum"] == "TAMAM" else s["kod"]
                self.assertEqual(gercek, beklenen_deger, f"{pol} politikasında Talep {t_no} uyuşmadı")

    def test_canli_mod_paralellik_ve_gunluk_tutarliligi(self) -> None:
        """
        Canlı mod:
        - Günlük tutarlılığını doğrular.
        - Farklı kullanıcılara ve farklı slotlara yönelik taleplerin birbirini beklemediğini doğrular.
        """
        canli_sonuc = canli_mod_calistir(self.ayarlar, self.talepler)
        self.assertTrue(canli_sonuc["tutarlilik"]["gecerli"])
        self.assertEqual(len(canli_sonuc["gunluk"]), len(self.talepler))

        # Senaryo 3 (4 işçi, 20 talep, ters sıralı paket kilitleri) ile deadlock olmamasını ve tutarlılığı sına
        ayarlar3 = baslangic_oku(str(ORNEKLER / "heavy_contention/start.json"))
        talepler3 = talepleri_oku(str(ORNEKLER / "heavy_contention/requests.jsonl"))
        canli3 = canli_mod_calistir(ayarlar3, talepler3)
        self.assertTrue(canli3["tutarlilik"]["gecerli"])
        self.assertEqual(len(canli3["gunluk"]), 20)

    def test_hazir_senaryolar(self) -> None:
        """Her örnek klasördeki talepler, expected.jsonl içindeki sonuçları birebir vermeli."""
        for klasor in sorted(ORNEKLER.iterdir()):
            with self.subTest(klasor.name):
                sonuc = simulasyon_calistir(baslangic_oku(str(klasor / "start.json")),
                                            talepleri_oku(str(klasor / "requests.jsonl")))
                beklenen = (klasor / "expected.jsonl").read_text(encoding="utf-8").strip()
                self.assertEqual(simulasyon_jsonl_olustur(sonuc), beklenen)

    def test_kilitlenme_olmadan_tekrar_tekrar(self) -> None:
        """Ters sıralı paketler çok sayıda iş parçacığıyla, beklemesiz ve art arda yarışır."""
        for ad in ("heavy_contention", "morning_rush"):
            ayarlar = baslangic_oku(str(ORNEKLER / ad / "start.json"))
            ayarlar.isci_sayisi = 12
            talepler = talepleri_oku(str(ORNEKLER / ad / "requests.jsonl"))
            for _ in range(100):
                sonuc = canli_mod_calistir(ayarlar, talepler, yavaslatma=0)
                self.assertEqual(sonuc["tutarlilik"]["hatalar"], [])

    def test_bozuk_gunluk_yakalanir(self) -> None:
        """Denetim gerçekten denetliyor mu: sonucu değiştirilmiş bir günlük geçersiz sayılmalı."""
        gunluk = canli_mod_calistir(self.ayarlar, self.talepler, yavaslatma=0)["gunluk"]
        kayit = next(k for k in gunluk if k["durum"] == "TAMAM")
        kayit.update(durum="RED", kod="SLOT_DOLU")
        self.assertFalse(gunluk_tutarliligi_denetle(self.ayarlar, self.talepler, gunluk)["gecerli"])


if __name__ == "__main__":
    unittest.main()
