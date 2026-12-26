"""Web arayüzü: static/ klasörünü sunar ve motoru JSON uçlarıyla açar.

GET  /api/samples      samples/ klasöründeki hazır senaryolar
POST /api/simulate     tek politikayla simülasyon
POST /api/compare      aynı talepler, dört politika
POST /api/live         gerçek iş parçacıklarıyla çalıştırmayı başlatır, kimliğini döndürür
GET  /api/live/<id>    çalışmanın o anki durumu
"""
import copy
import json
import threading
import time
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from .live import canli_mod_calistir
from .models import BaslangicAyarlari, Talep, baslangic_dict_coz, talepleri_oku
from .simulation import istek_ozeti_olustur, simulasyon_calistir, simulasyon_jsonl_olustur

STATIK = Path(__file__).resolve().parent / "static"
ORNEKLER = Path(__file__).resolve().parent.parent / "samples"
SIRALAMA = ("morning_rush", "basic", "refusals_and_aging", "heavy_contention")
POLITIKALAR = ("FCFS", "SJF", "ONCELIK", "RR")
EN_KUCUK = {"isci_sayisi": 1, "kuantum_ms": 1, "baglam_ms": 0, "yaslanma_ms": 1}
EN_FAZLA_ISCI = 16
EN_FAZLA_CALISMA = 20       # bellekte tutulan canlı çalışma sayısı

_calismalar: Dict[str, Dict[str, Any]] = {}
_calisma_kilidi = threading.Lock()


def ornekleri_listele() -> List[Dict[str, Any]]:
    klasorler = sorted((k for k in ORNEKLER.iterdir() if (k / "start.json").exists()),
                       key=lambda k: (SIRALAMA.index(k.name) if k.name in SIRALAMA else len(SIRALAMA), k.name))
    return [{"id": k.name,
             "baslangic": (k / "start.json").read_text(encoding="utf-8-sig"),
             "talepler": (k / "requests.jsonl").read_text(encoding="utf-8-sig")} for k in klasorler]


def girdiyi_coz(govde: Dict[str, Any]) -> Tuple[BaslangicAyarlari, List[Talep]]:
    """Senaryo metinlerini okur, ekrandan değiştirilen ayarları üzerine yazar."""
    veri = json.loads(govde["baslangic"])
    ayar = govde.get("ayar") or {}
    if "politika" in ayar:
        veri["politika"] = str(ayar["politika"])
    for ad, en_kucuk in EN_KUCUK.items():
        if ad in ayar:
            veri[ad] = max(en_kucuk, int(ayar[ad]))
    ayarlar = baslangic_dict_coz(veri)
    if ayarlar.politika not in POLITIKALAR:
        raise ValueError(f"politika: {ayarlar.politika}")
    if not 1 <= ayarlar.isci_sayisi <= EN_FAZLA_ISCI:
        raise ValueError(f"isci_sayisi: 1-{EN_FAZLA_ISCI}")
    talepler = talepleri_oku(govde["talepler"], dosya_mi=False)
    if not talepler or any(t.islem_ms <= 0 or t.varis_ms < 0 for t in talepler):
        raise ValueError("islem_ms > 0, varis_ms >= 0")
    return ayarlar, talepler


def simulasyon(govde: Dict[str, Any]) -> Dict[str, Any]:
    ayarlar, talepler = girdiyi_coz(govde)
    sonuc = simulasyon_calistir(ayarlar, talepler, detayli_gecmis=True)
    return {
        "ozet": sonuc["ozet"],
        "talepler": sonuc["detayli_talepler"],
        "cizelge": sonuc["zaman_cizelgesi"],
        "olaylar": sonuc["olay_gecmisi"],
        "isci_sayisi": ayarlar.isci_sayisi,
        "kullanicilar": {k.id: k.rol for k in ayarlar.kullanicilar.values()},
        "roller": {r.ad: {"oncelik": r.oncelik, "kota": r.kota} for r in ayarlar.roller.values()},
        "jsonl": simulasyon_jsonl_olustur(sonuc),
    }


def karsilastirma(govde: Dict[str, Any]) -> Dict[str, Any]:
    ayarlar, talepler = girdiyi_coz(govde)
    sonuclar = {}
    for politika in POLITIKALAR:
        kopya = copy.copy(ayarlar)
        kopya.politika = politika
        s = simulasyon_calistir(kopya, talepler, detayli_gecmis=True)
        sonuclar[politika] = {"ozet": s["ozet"], "talepler": s["detayli_talepler"], "cizelge": s["zaman_cizelgesi"]}
    return {"isci_sayisi": ayarlar.isci_sayisi, "politikalar": sonuclar,
            "kullanicilar": {k.id: k.rol for k in ayarlar.kullanicilar.values()}}


def canli_baslat(govde: Dict[str, Any]) -> Dict[str, Any]:
    ayarlar, talepler = girdiyi_coz(govde)
    yavaslatma = min(100.0, max(1.0, float(govde.get("yavaslatma", 1))))
    bilgi = {t.no: {"kullanici": t.kullanici, "tur": t.tur, "istek": istek_ozeti_olustur(t)} for t in talepler}
    calisma: Dict[str, Any] = {"bitti": False, "toplam": len(talepler), "isci_sayisi": ayarlar.isci_sayisi,
                               "kullanicilar": {k.id: k.rol for k in ayarlar.kullanicilar.values()},
                               "gunluk": [], "calisan": {}, "sonuc": None}
    baslangic = time.perf_counter()
    calisma["baslangic"] = baslangic
    kimlik = uuid.uuid4().hex
    with _calisma_kilidi:
        while len(_calismalar) >= EN_FAZLA_CALISMA:
            _calismalar.pop(next(iter(_calismalar)))
        _calismalar[kimlik] = calisma

    def kaydet(olay: Dict[str, Any]) -> None:
        kayit = {**olay["kayit"], **bilgi[olay["kayit"]["no"]],
                 "baslama_ms": olay["baslama_ms"], "bitis_ms": olay["gecen_ms"]}
        with _calisma_kilidi:
            calisma["gunluk"].append(kayit)
            calisma["calisan"].pop(kayit["isci"], None)

    def basladi(isci: int, no: int, baslama_ms: int) -> None:
        with _calisma_kilidi:
            calisma["calisan"][isci] = {"no": no, "isci": isci, "baslama_ms": baslama_ms, **bilgi[no]}

    def calistir() -> None:
        s = canli_mod_calistir(ayarlar, talepler, kaydet, yavaslatma, basladi)
        with _calisma_kilidi:
            calisma["gunluk"].sort(key=lambda k: k["sira"])
            calisma["sonuc"] = {"sure_ms": s["gecen_sure_ms"], "tamam": s["tamam"], "red": s["red"],
                                "tutarli": s["tutarlilik"]["gecerli"], "hatalar": s["tutarlilik"]["hatalar"]}
            calisma["bitti"] = True

    threading.Thread(target=calistir, daemon=True).start()
    return {"id": kimlik}


class Istek(SimpleHTTPRequestHandler):
    UCLAR = {"/api/simulate": simulasyon, "/api/compare": karsilastirma, "/api/live": canli_baslat}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIK), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, veri: Any, kod: int = 200) -> None:
        govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self) -> None:
        yol = urlparse(self.path).path
        if yol == "/api/samples":
            self._json(ornekleri_listele())
        elif yol.startswith("/api/live/"):
            with _calisma_kilidi:
                calisma = _calismalar.get(yol.rsplit("/", 1)[1])
                kopya = None
                if calisma:
                    kopya = {**calisma, "gunluk": list(calisma["gunluk"]), "calisan": list(calisma["calisan"].values()),
                             "gecen_ms": int((time.perf_counter() - calisma["baslangic"]) * 1000)}
            self._json(kopya or {"hata": "not found"}, 200 if kopya else 404)
        else:
            super().do_GET()

    def do_POST(self) -> None:
        islem = self.UCLAR.get(urlparse(self.path).path)
        uzunluk = int(self.headers.get("Content-Length", 0))
        ham = self.rfile.read(uzunluk)
        if islem is None:
            self._json({"hata": "not found"}, 404)
            return
        try:
            self._json(islem(json.loads(ham)))
        except (ValueError, KeyError, TypeError, AttributeError) as hata:
            self._json({"hata": f"{type(hata).__name__}: {hata}"}, 400)


def sunucuyu_baslat(port: int = 8080) -> None:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Istek)
    print(f"http://127.0.0.1:{port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.server_close()
