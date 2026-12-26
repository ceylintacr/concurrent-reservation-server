from typing import Dict, Optional, Tuple
from .models import BaslangicAyarlari, Talep


class RezervasyonDurumu:
    """
    Rezervasyon kurallarını ve doğrulama sırasını yöneten durum sınıfı.
    Hem simülasyon modunda hem de canlı modda (kilitler altında veya günlük doğrulamasında) kullanılır.
    """

    def __init__(self, ayarlar: BaslangicAyarlari):
        self.ayarlar = ayarlar
        # (kaynak_id, slot_no) -> kullanici_id veya None
        self.slot_sahipleri: Dict[Tuple[str, int], Optional[str]] = {}
        for k_id, kaynak in ayarlar.kaynaklar.items():
            for s in range(1, kaynak.slot_sayisi + 1):
                self.slot_sahipleri[(k_id, s)] = None

        # kullanici_id -> elindeki slot sayısı
        self.kullanici_slot_sayisi: Dict[str, int] = {
            u_id: 0 for u_id in ayarlar.kullanicilar.keys()
        }

    def kullanici_var_mi(self, kullanici_id: str) -> bool:
        if kullanici_id not in self.ayarlar.kullanicilar:
            return False
        rol_adi = self.ayarlar.kullanicilar[kullanici_id].rol
        return rol_adi in self.ayarlar.roller

    def kullanici_kotasi(self, kullanici_id: str) -> int:
        rol_adi = self.ayarlar.kullanicilar[kullanici_id].rol
        return self.ayarlar.roller[rol_adi].kota

    def kaynak_slot_gecerli_mi(self, kaynak_id: Optional[str], slot: Optional[int]) -> bool:
        if kaynak_id is None or slot is None:
            return False
        if kaynak_id not in self.ayarlar.kaynaklar:
            return False
        kaynak = self.ayarlar.kaynaklar[kaynak_id]
        return 1 <= slot <= kaynak.slot_sayisi

    def talep_uygula(self, talep: Talep) -> Tuple[str, Optional[str]]:
        """
        Talebi rezervasyon kurallarına göre değerlendirir ve uygular.
        Dönüş: (durum, kod) -> ("TAMAM", None) veya ("RED", HATA_KODU)
        """
        tur = talep.tur

        if tur == "rezervasyon":
            # Doğrulama sırası: BULUNAMADI, SLOT_DOLU, KOTA_DOLU
            if not self.kullanici_var_mi(talep.kullanici):
                return ("RED", "BULUNAMADI")
            if not self.kaynak_slot_gecerli_mi(talep.kaynak, talep.slot):
                return ("RED", "BULUNAMADI")

            anahtar = (talep.kaynak, talep.slot)  # type: ignore
            if self.slot_sahipleri[anahtar] is not None:
                return ("RED", "SLOT_DOLU")

            mevcut = self.kullanici_slot_sayisi[talep.kullanici]
            kota = self.kullanici_kotasi(talep.kullanici)
            if mevcut + 1 > kota:
                return ("RED", "KOTA_DOLU")

            # Uygula
            self.slot_sahipleri[anahtar] = talep.kullanici
            self.kullanici_slot_sayisi[talep.kullanici] = mevcut + 1
            return ("TAMAM", None)

        elif tur == "paket":
            # Doğrulama sırası: GECERSIZ_PAKET, BULUNAMADI, SLOT_DOLU, KOTA_DOLU
            kalemler = talep.kalemler
            if len(kalemler) not in (2, 3):
                return ("RED", "GECERSIZ_PAKET")

            istenen_anahtarlar = [(k.kaynak, k.slot) for k in kalemler]
            if len(set(istenen_anahtarlar)) != len(istenen_anahtarlar):
                return ("RED", "GECERSIZ_PAKET")

            if not self.kullanici_var_mi(talep.kullanici):
                return ("RED", "BULUNAMADI")
            for k_id, s_no in istenen_anahtarlar:
                if not self.kaynak_slot_gecerli_mi(k_id, s_no):
                    return ("RED", "BULUNAMADI")

            for anahtar in istenen_anahtarlar:
                if self.slot_sahipleri[anahtar] is not None:
                    return ("RED", "SLOT_DOLU")

            mevcut = self.kullanici_slot_sayisi[talep.kullanici]
            kota = self.kullanici_kotasi(talep.kullanici)
            if mevcut + len(istenen_anahtarlar) > kota:
                return ("RED", "KOTA_DOLU")

            # Uygula (Ya tüm kalemler alınır ya da hiçbiri)
            for anahtar in istenen_anahtarlar:
                self.slot_sahipleri[anahtar] = talep.kullanici
            self.kullanici_slot_sayisi[talep.kullanici] = mevcut + len(istenen_anahtarlar)
            return ("TAMAM", None)

        elif tur == "iptal":
            # Doğrulama sırası: BULUNAMADI, SAHIP_DEGIL
            if not self.kullanici_var_mi(talep.kullanici):
                return ("RED", "BULUNAMADI")
            if not self.kaynak_slot_gecerli_mi(talep.kaynak, talep.slot):
                return ("RED", "BULUNAMADI")

            anahtar = (talep.kaynak, talep.slot)  # type: ignore
            sahip = self.slot_sahipleri[anahtar]
            if sahip is None or sahip != talep.kullanici:
                return ("RED", "SAHIP_DEGIL")

            # Uygula
            self.slot_sahipleri[anahtar] = None
            self.kullanici_slot_sayisi[talep.kullanici] -= 1
            return ("TAMAM", None)

        else:
            return ("RED", "BULUNAMADI")

    def anlik_goruntu(self) -> Dict[str, Dict[str, Optional[str]]]:
        """Kaynak -> Slot -> Sahip sözlüğü döndürür (Arayüz görselleştirmesi için)."""
        sonuc: Dict[str, Dict[str, Optional[str]]] = {}
        for k_id, kaynak in self.ayarlar.kaynaklar.items():
            sonuc[k_id] = {}
            for s in range(1, kaynak.slot_sayisi + 1):
                sonuc[k_id][str(s)] = self.slot_sahipleri.get((k_id, s))
        return sonuc
