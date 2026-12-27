"""Службове 27.12: стан однієї статті в Google. Лише друкує."""
import requests, gsc
u = "https://acmc.ua/kutya-vecherya-dlya-hreshchenyh-i-kolyadky-%e2%80%93-yaki-rizdvyani-zvychayi-pam%e2%80%99yatayut-na-donechchyni/"
t = gsc._token()
for url in (u, u.replace("%e2%80%93", "%E2%80%93").replace("%e2%80%99", "%E2%80%99")):
    j = requests.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", headers={"Authorization": f"Bearer {t}"},
                      json={"inspectionUrl": url, "siteUrl": "sc-domain:acmc.ua"}, timeout=60).json()
    i = j.get("inspectionResult", {}).get("indexStatusResult", {})
    print("KUT", i.get("coverageState"), "|", i.get("pageFetchState"), "|", i.get("lastCrawlTime"), "|", i.get("googleCanonical"))
