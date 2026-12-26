"""Web uçlarını gerçek bir sunucu üzerinden dener."""
import json
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

from reservation_server.web import Istek


class WebTestleri(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sunucu = ThreadingHTTPServer(("127.0.0.1", 0), Istek)
        cls.adres = f"http://127.0.0.1:{cls.sunucu.server_port}"
        threading.Thread(target=cls.sunucu.serve_forever, daemon=True).start()
        cls.ornek = {k: v for k, v in cls.cagir("/api/samples")[0].items() if k != "id"}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.sunucu.shutdown()
        cls.sunucu.server_close()

    @classmethod
    def cagir(cls, yol: str, govde=None):
        veri = None if govde is None else json.dumps(govde).encode("utf-8")
        with urlopen(cls.adres + yol, veri, timeout=10) as yanit:
            return json.loads(yanit.read())

    def test_sayfa_acilir(self) -> None:
        with urlopen(self.adres + "/", timeout=10) as yanit:
            self.assertIn(b"app.js", yanit.read())

    def test_ekrandaki_ayar_dosyadakinin_yerine_gecer(self) -> None:
        sonuc = self.cagir("/api/simulate", {**self.ornek, "ayar": {"politika": "SJF", "isci_sayisi": 1}})
        self.assertEqual({p["isci"] for p in sonuc["cizelge"]}, {1})

    def test_karsilastirma_tek_simulasyonla_ayni(self) -> None:
        hepsi = self.cagir("/api/compare", self.ornek)["politikalar"]
        for politika, sonuc in hepsi.items():
            tek = self.cagir("/api/simulate", {**self.ornek, "ayar": {"politika": politika}})
            self.assertEqual(sonuc["talepler"], tek["talepler"])

    def test_canli_calisma(self) -> None:
        kimlik = self.cagir("/api/live", {**self.ornek, "yavaslatma": 1})["id"]
        son = time.monotonic() + 10
        while not (durum := self.cagir(f"/api/live/{kimlik}"))["bitti"] and time.monotonic() < son:
            time.sleep(0.02)
        self.assertTrue(durum["sonuc"]["tutarli"])
        self.assertEqual(len(durum["gunluk"]), durum["toplam"])
        self.assertEqual(durum["calisan"], [])

    def test_bozuk_girdi(self) -> None:
        for bozuk in ({"baslangic": "{", "talepler": ""}, {"baslangic": "{}", "talepler": ""},
                      {**self.ornek, "ayar": {"politika": "YOK"}}, {**self.ornek, "ayar": {"isci_sayisi": 500}}, {}):
            with self.assertRaises(HTTPError) as hata:
                self.cagir("/api/simulate", bozuk)
            self.assertEqual(hata.exception.code, 400)
            hata.exception.close()


if __name__ == "__main__":
    unittest.main()
