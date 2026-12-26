"""Komut satırı.

python -m reservation_server                                  web arayüzünü açar
python -m reservation_server start.json requests.jsonl        simülasyon sonuçlarını yazar
python -m reservation_server start.json requests.jsonl --live gerçek iş parçacıklarıyla çalıştırır
"""
import argparse
import sys

from . import (
    baslangic_oku,
    canli_jsonl_olustur,
    canli_mod_calistir,
    simulasyon_calistir,
    simulasyon_jsonl_olustur,
    talepleri_oku,
)


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m reservation_server")
    p.add_argument("start", nargs="?", help="settings, resources and users (JSON)")
    p.add_argument("requests", nargs="?", help="one request per line (JSONL)")
    p.add_argument("--live", action="store_true", help="use real threads instead of the simulation")
    p.add_argument("--port", type=int, default=8080, help="port of the web page (default: 8080)")
    secenekler = p.parse_args()

    if secenekler.start is None:
        from .web import sunucuyu_baslat

        sunucuyu_baslat(secenekler.port)
        return
    if secenekler.requests is None:
        p.error("give both start.json and requests.jsonl")

    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    ayarlar = baslangic_oku(secenekler.start)
    talepler = talepleri_oku(secenekler.requests)
    if secenekler.live:
        print(canli_jsonl_olustur(canli_mod_calistir(ayarlar, talepler)))
    else:
        print(simulasyon_jsonl_olustur(simulasyon_calistir(ayarlar, talepler)))


if __name__ == "__main__":
    main()
