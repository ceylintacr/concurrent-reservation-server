from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
import json
from .models import BaslangicAyarlari, Talep
from .rules import RezervasyonDurumu


@dataclass
class TalepSimulasyonDurumu:
    talep: Talep
    kalan_is_ms: int
    baslama_ms: Optional[int] = None
    bitis_ms: Optional[int] = None
    bekleme_ms: Optional[int] = None
    son_isci: Optional[int] = None
    durum: Optional[str] = None
    kod: Optional[str] = None
    sonuclanma_sirasi: Optional[int] = None


@dataclass
class IsciDurumu:
    id: int
    aktif_talep: Optional[TalepSimulasyonDurumu] = None
    son_calistirilan_talep_no: Optional[int] = None
    parca_bitis_ms: Optional[int] = None
    baglam_baslangic_ms: Optional[int] = None
    calisma_baslangic_ms: Optional[int] = None


@dataclass
class ZamanCizelgesiParcasi:
    isci: int
    talep_no: int
    baglam_baslangic_ms: Optional[int]
    baglam_bitis_ms: Optional[int]
    calisma_baslangic_ms: int
    calisma_bitis_ms: int
    not_bilgisi: str  # "bitti" veya "kuantum"
    son_parca_mi: bool = False
    talep_durumu: Optional[str] = None
    talep_kodu: Optional[str] = None


def etkin_oncelik_hesapla(
    talep: Talep,
    secim_ani_t: int,
    ayarlar: BaslangicAyarlari,
) -> int:
    rol_onceligi = 0
    if talep.kullanici in ayarlar.kullanicilar:
        rol_adi = ayarlar.kullanicilar[talep.kullanici].rol
        if rol_adi in ayarlar.roller:
            rol_onceligi = ayarlar.roller[rol_adi].oncelik
    yaslanma_payi = (secim_ani_t - talep.varis_ms) // ayarlar.yaslanma_ms
    return rol_onceligi + yaslanma_payi


def kuyruktan_talep_sec(
    hazir_kuyruk: List[TalepSimulasyonDurumu],
    politika: str,
    secim_ani_t: int,
    ayarlar: BaslangicAyarlari,
) -> TalepSimulasyonDurumu:
    """
    Zamanlama politikaları:
    - FCFS: Varış zamanı en küçük olan. Eşitse talep numarası küçük olan.
    - SJF: İşlem süresi en kısa olan. Eşitse varış zamanı küçük olan, o da eşitse talep numarası küçük olan.
    - ONCELIK: Etkin önceliği en yüksek olan. Eşitse varış zamanı küçük olan, o da eşitse talep numarası küçük olan.
    - RR: Kuyruğun başındaki talep.
    """
    if politika == "RR":
        return hazir_kuyruk.pop(0)

    elif politika == "FCFS":
        en_iyi_indeks = min(
            range(len(hazir_kuyruk)),
            key=lambda i: (hazir_kuyruk[i].talep.varis_ms, hazir_kuyruk[i].talep.no),
        )
        return hazir_kuyruk.pop(en_iyi_indeks)

    elif politika == "SJF":
        en_iyi_indeks = min(
            range(len(hazir_kuyruk)),
            key=lambda i: (
                hazir_kuyruk[i].talep.islem_ms,
                hazir_kuyruk[i].talep.varis_ms,
                hazir_kuyruk[i].talep.no,
            ),
        )
        return hazir_kuyruk.pop(en_iyi_indeks)

    elif politika == "ONCELIK":
        en_iyi_indeks = min(
            range(len(hazir_kuyruk)),
            key=lambda i: (
                -etkin_oncelik_hesapla(hazir_kuyruk[i].talep, secim_ani_t, ayarlar),
                hazir_kuyruk[i].talep.varis_ms,
                hazir_kuyruk[i].talep.no,
            ),
        )
        return hazir_kuyruk.pop(en_iyi_indeks)

    else:
        raise ValueError(f"Bilinmeyen politika: {politika}")


def simulasyon_calistir(
    ayarlar: BaslangicAyarlari,
    talepler: List[Talep],
    detayli_gecmis: bool = False,
) -> Dict[str, Any]:
    """
    Simülasyonu rezervasyon ve zamanlama kurallarına göre çalıştırır.
    Hem CLI çıktısı için JSONL satırlarını hem de Web arayüzü için detaylı çizelge ve olay anı geçmişini üretir.
    """
    rezervasyon = RezervasyonDurumu(ayarlar)

    talep_durumlari: Dict[int, TalepSimulasyonDurumu] = {
        t.no: TalepSimulasyonDurumu(talep=t, kalan_is_ms=t.islem_ms)
        for t in talepler
    }

    varis_gruplari: Dict[int, List[TalepSimulasyonDurumu]] = {}
    for t in talepler:
        varis_gruplari.setdefault(t.varis_ms, []).append(talep_durumlari[t.no])
    for v_ms in varis_gruplari:
        varis_gruplari[v_ms].sort(key=lambda x: x.talep.no)

    kalan_varis_zamanlari = sorted(varis_gruplari.keys())

    isciler: List[IsciDurumu] = [
        IsciDurumu(id=i) for i in range(1, ayarlar.isci_sayisi + 1)
    ]

    hazir_kuyruk: List[TalepSimulasyonDurumu] = []
    zaman_cizelgesi: List[ZamanCizelgesiParcasi] = []
    olay_gecmisi: List[Dict[str, Any]] = []

    baglam_degisimi_sayisi = 0
    sonuclanma_sayaci = 0
    tamamlanan_talep_sayisi = 0
    toplam_talep_sayisi = len(talepler)

    while tamamlanan_talep_sayisi < toplam_talep_sayisi:
        # Bir sonraki olay anını bul
        # Olay anları, bir işçinin çalıştığı parçanın bittiği anlar ve taleplerin varış zamanlarıdır.
        # Not: Varış anında tüm işçiler meşgulse talep yalnızca hazır kuyruğa girer (Adım 2);
        # işçiler ancak parçaları bittiği olay anında (Adım 4) yeni talep alabilir.
        # Ancak RR'de o anda kuyruğa giriş sırası (Adım 2 varışlar, Adım 3 RR dönenler) korunmalıdır.
        aday_anlar: List[int] = []
        if kalan_varis_zamanlari:
            aday_anlar.append(kalan_varis_zamanlari[0])
        for isci in isciler:
            if isci.aktif_talep is not None and isci.parca_bitis_ms is not None:
                aday_anlar.append(isci.parca_bitis_ms)

        if not aday_anlar:
            break

        t = min(aday_anlar)

        # Adım 1: Bu anda biten parçalar ele alınır.
        # İşi tamamlanan talepler doğrulama kurallarına göre sonuçlanır.
        # RR politikasında işi bitmeyen talepler kuyruğa dönmek üzere ayrılır.
        bu_anda_biten_isler: List[TalepSimulasyonDurumu] = []
        ayrilan_rr_talepleri: List[TalepSimulasyonDurumu] = []

        for isci in isciler:
            if isci.aktif_talep is not None and isci.parca_bitis_ms == t:
                td = isci.aktif_talep
                bas_ms = isci.calisma_baslangic_ms if isci.calisma_baslangic_ms is not None else t
                calisan_sure = t - bas_ms
                td.kalan_is_ms -= calisan_sure
                td.son_isci = isci.id

                bitti_mi = td.kalan_is_ms == 0
                zaman_cizelgesi.append(
                    ZamanCizelgesiParcasi(
                        isci=isci.id,
                        talep_no=td.talep.no,
                        baglam_baslangic_ms=isci.baglam_baslangic_ms,
                        baglam_bitis_ms=bas_ms
                        if isci.baglam_baslangic_ms is not None
                        else None,
                        calisma_baslangic_ms=bas_ms,
                        calisma_bitis_ms=t,
                        not_bilgisi="bitti" if bitti_mi else "kuantum",
                        son_parca_mi=bitti_mi,
                    )
                )

                if bitti_mi:
                    bu_anda_biten_isler.append(td)
                else:
                    ayrilan_rr_talepleri.append(td)

                isci.aktif_talep = None
                isci.parca_bitis_ms = None
                isci.baglam_baslangic_ms = None
                isci.calisma_baslangic_ms = None

        # Aynı anda biten talepler talep numarası sırasıyla sonuçlanır.
        bu_anda_biten_isler.sort(key=lambda x: x.talep.no)
        for td in bu_anda_biten_isler:
            durum, kod = rezervasyon.talep_uygula(td.talep)
            td.bitis_ms = t
            td.bekleme_ms = t - td.talep.varis_ms - td.talep.islem_ms
            td.durum = durum
            td.kod = kod
            sonuclanma_sayaci += 1
            td.sonuclanma_sirasi = sonuclanma_sayaci
            tamamlanan_talep_sayisi += 1

        # Adım 2: Varış zamanı bu an olan talepler, talep numarası sırasıyla hazır kuyruğa eklenir.
        if kalan_varis_zamanlari and kalan_varis_zamanlari[0] == t:
            kalan_varis_zamanlari.pop(0)
            for yeni_td in varis_gruplari[t]:
                hazir_kuyruk.append(yeni_td)

        # Adım 3: Birinci adımda ayrılan talepler, talep numarası sırasıyla kuyruğun sonuna eklenir.
        ayrilan_rr_talepleri.sort(key=lambda x: x.talep.no)
        for ayrilan_td in ayrilan_rr_talepleri:
            hazir_kuyruk.append(ayrilan_td)

        # Adım 4: Boşta olan işçiler, en küçük numaralı işçiden başlayarak kuyruktan politikaya göre birer talep alır.
        for isci in isciler:
            if isci.aktif_talep is None and hazir_kuyruk:
                secilen_td = kuyruktan_talep_sec(
                    hazir_kuyruk, ayarlar.politika, t, ayarlar
                )

                # Bağlam değişimi:
                # İşçinin ilk talebinde bağlam değişimi olmaz.
                # İşçi bir önceki parçada çalıştırdığı talebi yeniden aldığında da bağlam değişimi olmaz.
                baglam_var_mi = (
                    isci.son_calistirilan_talep_no is not None
                    and isci.son_calistirilan_talep_no != secilen_td.talep.no
                    and ayarlar.baglam_ms > 0
                )

                if (
                    isci.son_calistirilan_talep_no is not None
                    and isci.son_calistirilan_talep_no != secilen_td.talep.no
                ):
                    if ayarlar.baglam_ms > 0:
                        baglam_degisimi_sayisi += 1

                ek_baglam_suresi = ayarlar.baglam_ms if baglam_var_mi else 0
                calisma_baslangic = t + ek_baglam_suresi

                if secilen_td.baslama_ms is None:
                    secilen_td.baslama_ms = calisma_baslangic

                if ayarlar.politika == "RR":
                    calisma_suresi = min(ayarlar.kuantum_ms, secilen_td.kalan_is_ms)
                else:
                    calisma_suresi = secilen_td.kalan_is_ms

                isci.aktif_talep = secilen_td
                isci.son_calistirilan_talep_no = secilen_td.talep.no
                isci.baglam_baslangic_ms = t if baglam_var_mi else None
                isci.calisma_baslangic_ms = calisma_baslangic
                isci.parca_bitis_ms = calisma_baslangic + calisma_suresi

        if detayli_gecmis:
            # Bu olay anının sonunda kuyruğun politikaya göre sıralı görünümünü de kaydet
            sirali_kuyruk_gorunumu = kuyruk_sirali_gorunum(
                hazir_kuyruk, ayarlar.politika, t, ayarlar
            )
            olay_gecmisi.append(
                {
                    "zaman_ms": t,
                    "hazir_kuyruk": sirali_kuyruk_gorunumu,
                    "slot_sahipleri": rezervasyon.anlik_goruntu(),
                    "kullanici_slot_sayilari": dict(rezervasyon.kullanici_slot_sayisi),
                }
            )

    # Zaman çizelgesindeki son parçalara talebin nihai durumunu/kodunu işle
    for parca in zaman_cizelgesi:
        td = talep_durumlari[parca.talep_no]
        parca.talep_durumu = td.durum
        parca.talep_kodu = td.kod

    # Ölçüler ve Özet
    sonuc_satirlari: List[Dict[str, Any]] = []
    toplam_sure_ms = 0
    toplam_bekleme_ms = 0
    en_uzun_bekleme_ms = 0
    tamam_sayisi = 0
    red_sayisi = 0

    for no in sorted(talep_durumlari.keys()):
        td = talep_durumlari[no]
        assert td.baslama_ms is not None
        assert td.bitis_ms is not None
        assert td.bekleme_ms is not None
        assert td.son_isci is not None
        assert td.durum is not None

        toplam_sure_ms = max(toplam_sure_ms, td.bitis_ms)
        toplam_bekleme_ms += td.bekleme_ms
        en_uzun_bekleme_ms = max(en_uzun_bekleme_ms, td.bekleme_ms)

        if td.durum == "TAMAM":
            tamam_sayisi += 1
        else:
            red_sayisi += 1

        satir: Dict[str, Any] = {
            "no": td.talep.no,
            "isci": td.son_isci,
            "baslama_ms": td.baslama_ms,
            "bitis_ms": td.bitis_ms,
            "bekleme_ms": td.bekleme_ms,
            "durum": td.durum,
        }
        if td.durum == "RED" and td.kod is not None:
            satir["kod"] = td.kod

        sonuc_satirlari.append(satir)

    ozet = {
        "toplam_sure_ms": toplam_sure_ms,
        "toplam_bekleme_ms": toplam_bekleme_ms,
        "en_uzun_bekleme_ms": en_uzun_bekleme_ms,
        "baglam_degisimi": baglam_degisimi_sayisi,
        "tamam": tamam_sayisi,
        "red": red_sayisi,
    }

    cikti: Dict[str, Any] = {
        "sonuclar": sonuc_satirlari,
        "ozet": ozet,
    }

    if detayli_gecmis:
        detayli_talepler = []
        for no in sorted(talep_durumlari.keys()):
            td = talep_durumlari[no]
            t_obj = td.talep
            istek_metni = istek_ozeti_olustur(t_obj)
            kullanici_rol = (
                ayarlar.kullanicilar[t_obj.kullanici].rol
                if t_obj.kullanici in ayarlar.kullanicilar
                else "TANIMSIZ"
            )
            detayli_talepler.append(
                {
                    "no": t_obj.no,
                    "varis_ms": t_obj.varis_ms,
                    "islem_ms": t_obj.islem_ms,
                    "tur": t_obj.tur,
                    "kullanici": t_obj.kullanici,
                    "rol": kullanici_rol,
                    "istek": istek_metni,
                    "isci": td.son_isci,
                    "baslama_ms": td.baslama_ms,
                    "bitis_ms": td.bitis_ms,
                    "bekleme_ms": td.bekleme_ms,
                    "durum": td.durum,
                    "kod": td.kod,
                    "sonuclanma_sirasi": td.sonuclanma_sirasi,
                }
            )

        cikti["detayli_talepler"] = detayli_talepler
        cikti["zaman_cizelgesi"] = [
            {
                "isci": p.isci,
                "talep_no": p.talep_no,
                "baglam_baslangic_ms": p.baglam_baslangic_ms,
                "baglam_bitis_ms": p.baglam_bitis_ms,
                "calisma_baslangic_ms": p.calisma_baslangic_ms,
                "calisma_bitis_ms": p.calisma_bitis_ms,
                "not": p.not_bilgisi,
                "son_parca_mi": p.son_parca_mi,
                "durum": p.talep_durumu,
                "kod": p.talep_kodu,
            }
            for p in zaman_cizelgesi
        ]
        cikti["olay_gecmisi"] = olay_gecmisi

    return cikti


def kuyruk_sirali_gorunum(
    hazir_kuyruk: List[TalepSimulasyonDurumu],
    politika: str,
    t: int,
    ayarlar: BaslangicAyarlari,
) -> List[Dict[str, Any]]:
    kopya = list(hazir_kuyruk)
    sirali: List[Dict[str, Any]] = []
    while kopya:
        secilen = kuyruktan_talep_sec(kopya, politika, t, ayarlar)
        sirali.append(
            {
                "no": secilen.talep.no,
                "kullanici": secilen.talep.kullanici,
                "tur": secilen.talep.tur,
                "varis_ms": secilen.talep.varis_ms,
                "islem_ms": secilen.talep.islem_ms,
                "kalan_is_ms": secilen.kalan_is_ms,
                "etkin_oncelik": etkin_oncelik_hesapla(secilen.talep, t, ayarlar),
            }
        )
    return sirali


def istek_ozeti_olustur(t: Talep) -> str:
    if t.tur in ("rezervasyon", "iptal"):
        return f"{t.kaynak} slot {t.slot}"
    elif t.tur == "paket":
        return " + ".join(f"{k.kaynak} slot {k.slot}" for k in t.kalemler)
    return t.tur


def simulasyon_jsonl_olustur(sonuc_verisi: Dict[str, Any]) -> str:
    satirlar: List[str] = []
    for s in sonuc_verisi["sonuclar"]:
        satirlar.append(json.dumps(s, ensure_ascii=False, separators=(",", ":")))
    satirlar.append(
        json.dumps(
            {"ozet": sonuc_verisi["ozet"]}, ensure_ascii=False, separators=(",", ":")
        )
    )
    return "\n".join(satirlar)
