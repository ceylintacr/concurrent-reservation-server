from typing import List, Dict, Optional, Tuple, Any, Callable
import threading
import queue
import time
import json
from .models import BaslangicAyarlari, Talep
from .rules import RezervasyonDurumu


class CanliModYonetici:
    """Slot sahiplerini tutar; her kullanıcının ve her slotun ayrı bir kilidi vardır."""

    def __init__(self, ayarlar: BaslangicAyarlari):
        self.ayarlar = ayarlar

        # Veri yapıları
        self.slot_sahipleri: Dict[Tuple[str, int], Optional[str]] = {}
        self.slot_kilitleri: Dict[Tuple[str, int], threading.Lock] = {}

        for k_id, kaynak in ayarlar.kaynaklar.items():
            for s in range(1, kaynak.slot_sayisi + 1):
                anahtar = (k_id, s)
                self.slot_sahipleri[anahtar] = None
                self.slot_kilitleri[anahtar] = threading.Lock()

        self.kullanici_slot_sayisi: Dict[str, int] = {}
        self.kullanici_kilitleri: Dict[str, threading.Lock] = {}
        for u_id in ayarlar.kullanicilar.keys():
            self.kullanici_slot_sayisi[u_id] = 0
            self.kullanici_kilitleri[u_id] = threading.Lock()

        # Yalnızca atomik sıra numarası almak ve günlük listesine eklemek için mikro-kilit
        # (Veri doğrulama veya durum güncelleme bu kilit altında yapılmaz; ilgili kaynak/kullanıcı kilitleri altında yapılır)
        self.gunluk_kilidi = threading.Lock()
        self.sira_sayaci = 0
        self.gunluk_kayitlari: List[Dict[str, Any]] = []

    def kullanici_var_mi(self, kullanici_id: str) -> bool:
        if kullanici_id not in self.ayarlar.kullanicilar:
            return False
        rol_adi = self.ayarlar.kullanicilar[kullanici_id].rol
        return rol_adi in self.ayarlar.roller

    def kullanici_kotasi(self, kullanici_id: str) -> int:
        rol_adi = self.ayarlar.kullanicilar[kullanici_id].rol
        return self.ayarlar.roller[rol_adi].kota

    def kaynak_slot_gecerli_mi(
        self, kaynak_id: Optional[str], slot: Optional[int]
    ) -> bool:
        if kaynak_id is None or slot is None:
            return False
        if kaynak_id not in self.ayarlar.kaynaklar:
            return False
        kaynak = self.ayarlar.kaynaklar[kaynak_id]
        return 1 <= slot <= kaynak.slot_sayisi

    def _gunluge_ekle(
        self, talep_no: int, isci_id: int, durum: str, kod: Optional[str]
    ) -> Dict[str, Any]:
        with self.gunluk_kilidi:
            self.sira_sayaci += 1
            kayit: Dict[str, Any] = {
                "sira": self.sira_sayaci,
                "no": talep_no,
                "isci": isci_id,
                "durum": durum,
            }
            if durum == "RED" and kod is not None:
                kayit["kod"] = kod
            self.gunluk_kayitlari.append(kayit)
            return kayit

    def talep_uygula_kilitli(self, talep: Talep, isci_id: int) -> Dict[str, Any]:
        """
        Rezervasyon kurallarına göre yalnızca ilgili kullanıcının ve ilgili slotların kilitlerini
        deterministik sırada alarak talebi uygular.
        """
        tur = talep.tur

        # Statik doğrulamalar (var olmayan kullanıcı/kaynak veya geçersiz paket yapısı)
        if tur == "rezervasyon":
            if not self.kullanici_var_mi(
                talep.kullanici
            ) or not self.kaynak_slot_gecerli_mi(talep.kaynak, talep.slot):
                return self._gunluge_ekle(talep.no, isci_id, "RED", "BULUNAMADI")

            anahtar = (talep.kaynak, talep.slot)  # type: ignore
            k_kilidi = self.kullanici_kilitleri[talep.kullanici]
            s_kilidi = self.slot_kilitleri[anahtar]

            # Deterministik kilit sırası: Önce kullanıcı kilidi, sonra slot kilidi
            with k_kilidi:
                with s_kilidi:
                    if self.slot_sahipleri[anahtar] is not None:
                        return self._gunluge_ekle(
                            talep.no, isci_id, "RED", "SLOT_DOLU"
                        )
                    mevcut = self.kullanici_slot_sayisi[talep.kullanici]
                    if mevcut + 1 > self.kullanici_kotasi(talep.kullanici):
                        return self._gunluge_ekle(
                            talep.no, isci_id, "RED", "KOTA_DOLU"
                        )
                    self.slot_sahipleri[anahtar] = talep.kullanici
                    self.kullanici_slot_sayisi[talep.kullanici] = mevcut + 1
                    return self._gunluge_ekle(talep.no, isci_id, "TAMAM", None)

        elif tur == "paket":
            kalemler = talep.kalemler
            if len(kalemler) not in (2, 3):
                return self._gunluge_ekle(
                    talep.no, isci_id, "RED", "GECERSIZ_PAKET"
                )
            istenen_anahtarlar = [(k.kaynak, k.slot) for k in kalemler]
            if len(set(istenen_anahtarlar)) != len(istenen_anahtarlar):
                return self._gunluge_ekle(
                    talep.no, isci_id, "RED", "GECERSIZ_PAKET"
                )

            if not self.kullanici_var_mi(talep.kullanici):
                return self._gunluge_ekle(talep.no, isci_id, "RED", "BULUNAMADI")
            for k_id, s_no in istenen_anahtarlar:
                if not self.kaynak_slot_gecerli_mi(k_id, s_no):
                    return self._gunluge_ekle(
                        talep.no, isci_id, "RED", "BULUNAMADI"
                    )

            # Kilitlenme önleme: Slot anahtarlarını kanonik (alfabetik + slot no) sıraya diz
            sirali_anahtarlar = sorted(istenen_anahtarlar)
            k_kilidi = self.kullanici_kilitleri[talep.kullanici]
            s_kilitleri = [self.slot_kilitleri[a] for a in sirali_anahtarlar]

            # Önce kullanıcı kilidini, ardından sıralı slot kilitlerini al
            k_kilidi.acquire()
            alinan_slot_kilitleri: List[threading.Lock] = []
            try:
                for sk in s_kilitleri:
                    sk.acquire()
                    alinan_slot_kilitleri.append(sk)

                # sırasıyla kontrol et: önce SLOT_DOLU, sonra KOTA_DOLU
                for anahtar in istenen_anahtarlar:
                    if self.slot_sahipleri[anahtar] is not None:
                        return self._gunluge_ekle(
                            talep.no, isci_id, "RED", "SLOT_DOLU"
                        )

                mevcut = self.kullanici_slot_sayisi[talep.kullanici]
                if mevcut + len(istenen_anahtarlar) > self.kullanici_kotasi(
                    talep.kullanici
                ):
                    return self._gunluge_ekle(
                        talep.no, isci_id, "RED", "KOTA_DOLU"
                    )

                for anahtar in istenen_anahtarlar:
                    self.slot_sahipleri[anahtar] = talep.kullanici
                self.kullanici_slot_sayisi[talep.kullanici] = mevcut + len(
                    istenen_anahtarlar
                )
                return self._gunluge_ekle(talep.no, isci_id, "TAMAM", None)
            finally:
                for sk in reversed(alinan_slot_kilitleri):
                    sk.release()
                k_kilidi.release()

        elif tur == "iptal":
            if not self.kullanici_var_mi(
                talep.kullanici
            ) or not self.kaynak_slot_gecerli_mi(talep.kaynak, talep.slot):
                return self._gunluge_ekle(talep.no, isci_id, "RED", "BULUNAMADI")

            anahtar = (talep.kaynak, talep.slot)  # type: ignore
            k_kilidi = self.kullanici_kilitleri[talep.kullanici]
            s_kilidi = self.slot_kilitleri[anahtar]

            with k_kilidi:
                with s_kilidi:
                    sahip = self.slot_sahipleri[anahtar]
                    if sahip is None or sahip != talep.kullanici:
                        return self._gunluge_ekle(
                            talep.no, isci_id, "RED", "SAHIP_DEGIL"
                        )
                    self.slot_sahipleri[anahtar] = None
                    self.kullanici_slot_sayisi[talep.kullanici] -= 1
                    return self._gunluge_ekle(talep.no, isci_id, "TAMAM", None)

        else:
            return self._gunluge_ekle(talep.no, isci_id, "RED", "BULUNAMADI")


def canli_mod_calistir(
    ayarlar: BaslangicAyarlari,
    talepler: List[Talep],
    ilerleme_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    yavaslatma: float = 1.0,
    baslama_callback: Optional[Callable[[int, int, int], None]] = None,
) -> Dict[str, Any]:
    """
    Canlı modu çalıştırır:
    1. İşçi sayısı kadar iş parçacığı çalışır. Talepler talep numarası sırasıyla ortak bir kuyruktan alınır.
       Varış zamanı canlı modda dikkate alınmaz.
    2. Her iş parçacığı aldığı talep için islem_ms kadar gerçek milisaniye bekler. Bu bekleme sırasında hiçbir kilit tutulmaz.
       yavaslatma, arayüzde izlenebilsin diye bu süreyi verilen kat kadar uzatır.
    3. Bekleme bitince talebin etkisi ince taneli kilitlerle uygulanır.
    4. Kilitlenme oluşmaz ve her talep dosyası için sonlanır.
    5. Günlük tutarlılığı denetlenir.
    """
    yonetici = CanliModYonetici(ayarlar)
    ortak_kuyruk: "queue.Queue[Talep]" = queue.Queue()

    # Talepler talep numarası sırasıyla ortak kuyruğa konur
    for t in sorted(talepler, key=lambda x: x.no):
        ortak_kuyruk.put(t)

    baslangic_zamani = time.perf_counter()

    def isci_gorevi(isci_id: int) -> None:
        while True:
            try:
                talep = ortak_kuyruk.get_nowait()
            except queue.Empty:
                break

            try:
                # islem_ms kadar gerçek milisaniye bekler. Hiçbir kilit tutulmaz.
                baslama_ms = int((time.perf_counter() - baslangic_zamani) * 1000)
                if baslama_callback is not None:
                    baslama_callback(isci_id, talep.no, baslama_ms)
                time.sleep(talep.islem_ms * yavaslatma / 1000.0)

                # Bekleme bitince etkiyi uygula
                kayit = yonetici.talep_uygula_kilitli(talep, isci_id)

                if ilerleme_callback is not None:
                    gecen_ms = int((time.perf_counter() - baslangic_zamani) * 1000)
                    ilerleme_callback(
                        {
                            "kayit": kayit,
                            "islenecek_toplam": len(talepler),
                            "islenen_sayisi": len(yonetici.gunluk_kayitlari),
                            "baslama_ms": baslama_ms,
                            "gecen_ms": gecen_ms,
                        }
                    )
            finally:
                ortak_kuyruk.task_done()

    threadler: List[threading.Thread] = []
    for i in range(1, ayarlar.isci_sayisi + 1):
        th = threading.Thread(target=isci_gorevi, args=(i,), name=f"Isci-{i}")
        th.start()
        threadler.append(th)

    for th in threadler:
        th.join()

    gecen_toplam_ms = int((time.perf_counter() - baslangic_zamani) * 1000)

    # Sıra alanına göre sırala
    sirali_gunluk = sorted(yonetici.gunluk_kayitlari, key=lambda x: x["sira"])

    # Günlük tutarlılığını tek iş parçacığıyla yeniden işleyerek denetle
    tutarlilik = gunluk_tutarliligi_denetle(ayarlar, talepler, sirali_gunluk)

    tamam_sayisi = sum(1 for k in sirali_gunluk if k["durum"] == "TAMAM")
    red_sayisi = sum(1 for k in sirali_gunluk if k["durum"] == "RED")

    return {
        "gunluk": sirali_gunluk,
        "tutarlilik": tutarlilik,
        "gecen_sure_ms": gecen_toplam_ms,
        "tamam": tamam_sayisi,
        "red": red_sayisi,
    }


def gunluk_tutarliligi_denetle(
    ayarlar: BaslangicAyarlari,
    talepler: List[Talep],
    gunluk: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Günlükteki talepler sira alanına göre tek iş parçacığıyla yeniden işlendiğinde
    her satırın durumu ve kodu aynı çıkmalıdır. Her talep günlükte tam bir kez bulunmalıdır.
    """
    talep_haritasi = {t.no: t for t in talepler}
    beklenen_nolar = set(talep_haritasi.keys())
    gorulen_nolar = [k["no"] for k in gunluk]

    hatalar: List[str] = []

    if len(gorulen_nolar) != len(beklenen_nolar) or set(gorulen_nolar) != beklenen_nolar:
        hatalar.append(
            f"Talep kümesi uyuşmazlığı: Beklenen {len(beklenen_nolar)} tekil talep, günlükte {len(gorulen_nolar)} kayıt var."
        )

    siralar = [k["sira"] for k in gunluk]
    if siralar != list(range(1, len(gunluk) + 1)):
        hatalar.append("Sıra numaraları 1'den başlayarak ardışık değil.")

    dogrulayici = RezervasyonDurumu(ayarlar)
    uyusmayan_satirlar: List[Dict[str, Any]] = []

    for kayit in sorted(gunluk, key=lambda x: x["sira"]):
        no = kayit["no"]
        if no not in talep_haritasi:
            hatalar.append(f"Günlükte tanımsız talep numarası: {no}")
            continue
        talep = talep_haritasi[no]
        beklenen_durum, beklenen_kod = dogrulayici.talep_uygula(talep)
        gercek_durum = kayit.get("durum")
        gercek_kod = kayit.get("kod")

        if beklenen_durum != gercek_durum or beklenen_kod != gercek_kod:
            uyusmayan_satirlar.append(
                {
                    "sira": kayit["sira"],
                    "no": no,
                    "gunluk_durum": gercek_durum,
                    "gunluk_kod": gercek_kod,
                    "beklenen_durum": beklenen_durum,
                    "beklenen_kod": beklenen_kod,
                }
            )
            hatalar.append(
                f"Sıra {kayit['sira']} (Talep {no}): Günlükte ({gercek_durum}, {gercek_kod}), tek iş parçacıklı doğrulamada ({beklenen_durum}, {beklenen_kod}) çıktı."
            )

    return {
        "gecerli": len(hatalar) == 0,
        "toplam_kayit": len(gunluk),
        "hatalar": hatalar,
        "uyusmayan_satirlar": uyusmayan_satirlar,
        "son_slot_durumu": dogrulayici.anlik_goruntu(),
    }


def canli_jsonl_olustur(canli_sonuc: Dict[str, Any]) -> str:
    satirlar: List[str] = []
    for k in canli_sonuc["gunluk"]:
        satirlar.append(json.dumps(k, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(satirlar)
