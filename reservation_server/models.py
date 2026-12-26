from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
import json


@dataclass
class Rol:
    ad: str
    oncelik: int
    kota: int


@dataclass
class Kaynak:
    id: str
    slot_sayisi: int


@dataclass
class Kullanici:
    id: str
    rol: str


@dataclass
class Kalem:
    kaynak: str
    slot: int


@dataclass
class Talep:
    no: int
    varis_ms: int
    islem_ms: int
    tur: str  # "rezervasyon", "paket", "iptal"
    kullanici: str
    kaynak: Optional[str] = None
    slot: Optional[int] = None
    kalemler: List[Kalem] = field(default_factory=list)
    raw_data: Dict[str, Any] = field(default_factory=dict)


@dataclass
class BaslangicAyarlari:
    politika: str
    isci_sayisi: int
    kuantum_ms: int
    baglam_ms: int
    yaslanma_ms: int
    roller: Dict[str, Rol]
    kaynaklar: Dict[str, Kaynak]
    kullanicilar: Dict[str, Kullanici]
    raw_data: Dict[str, Any] = field(default_factory=dict)


def baslangic_oku(icerik_veya_yol: str, dosya_mi: bool = True) -> BaslangicAyarlari:
    if dosya_mi:
        with open(icerik_veya_yol, "r", encoding="utf-8-sig") as f:
            veri = json.load(f)
    else:
        veri = json.loads(icerik_veya_yol)

    return baslangic_dict_coz(veri)


def baslangic_dict_coz(veri: Dict[str, Any]) -> BaslangicAyarlari:
    roller: Dict[str, Rol] = {}
    for rol_adi, rol_bilgi in veri.get("roller", {}).items():
        roller[rol_adi] = Rol(
            ad=rol_adi,
            oncelik=int(rol_bilgi["oncelik"]),
            kota=int(rol_bilgi["kota"]),
        )

    kaynaklar: Dict[str, Kaynak] = {}
    for k in veri.get("kaynaklar", []):
        kaynaklar[k["id"]] = Kaynak(
            id=k["id"],
            slot_sayisi=int(k["slot_sayisi"]),
        )

    kullanicilar: Dict[str, Kullanici] = {}
    for u in veri.get("kullanicilar", []):
        kullanicilar[u["id"]] = Kullanici(
            id=u["id"],
            rol=u["rol"],
        )

    return BaslangicAyarlari(
        politika=str(veri.get("politika", "FCFS")),
        isci_sayisi=int(veri.get("isci_sayisi", 1)),
        kuantum_ms=int(veri.get("kuantum_ms", 20)),
        baglam_ms=int(veri.get("baglam_ms", 0)),
        yaslanma_ms=int(veri.get("yaslanma_ms", 50)),
        roller=roller,
        kaynaklar=kaynaklar,
        kullanicilar=kullanicilar,
        raw_data=veri,
    )


def talepleri_oku(icerik_veya_yol: str, dosya_mi: bool = True) -> List[Talep]:
    if dosya_mi:
        with open(icerik_veya_yol, "r", encoding="utf-8-sig") as f:
            satirlar = f.readlines()
    else:
        satirlar = icerik_veya_yol.splitlines()

    talepler: List[Talep] = []
    no = 0
    for satir in satirlar:
        satir = satir.strip().lstrip("\ufeff")
        if not satir:
            continue
        no += 1
        veri = json.loads(satir)
        kalemler = [
            Kalem(kaynak=str(k["kaynak"]), slot=int(k["slot"]))
            for k in veri.get("kalemler", [])
        ]
        talep = Talep(
            no=no,
            varis_ms=int(veri["varis_ms"]),
            islem_ms=int(veri["islem_ms"]),
            tur=str(veri["tur"]),
            kullanici=str(veri["kullanici"]),
            kaynak=str(veri["kaynak"]) if "kaynak" in veri and veri["kaynak"] is not None else None,
            slot=int(veri["slot"]) if "slot" in veri and veri["slot"] is not None else None,
            kalemler=kalemler,
            raw_data=veri,
        )
        talepler.append(talep)
    return talepler
