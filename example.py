#!/usr/bin/env python3
"""
يعرض محركات سيارتك في كتالوج RockAuto، ومع كل محرك رابط صفحة قطعه.

يقرأ صفحات الكتالوج العامة فقط، ويعرّف بنفسه كبرنامج،
ولا يستخدم أي تخطي للكابتشا ولا يحتاج حساب.

التشغيل:  python example.py
"""

from urllib.parse import quote, unquote_plus, urljoin

import httpx
from bs4 import BeautifulSoup

CATALOG = "https://www.rockauto.com/en/catalog/"
HEADERS = {"User-Agent": "rockauto-personal-lookup/1.0 (personal use)"}


def slug(text):
    """'Land Cruiser' -> 'land+cruiser' (نفس صيغة روابط الموقع)."""
    return quote("+".join(text.lower().split()), safe="+&-.")


def catalog_links(client, *steps):
    """يرجع أجزاء كل رابط متفرع من الصفحة المطلوبة، مع الرابط الكامل."""
    path = ",".join(steps)
    response = client.get(CATALOG + path)
    response.raise_for_status()
    found = []
    for link in BeautifulSoup(response.text, "html.parser").find_all("a", href=True):
        url = urljoin(CATALOG, link["href"])
        if url.lower().startswith((CATALOG + path + ",").lower()):
            found.append((url[len(CATALOG):].split(","), url))
    return found


def get_models(client, make, year):
    return sorted({unquote_plus(p[2]).upper() for p, _ in catalog_links(client, make, year)})


def get_engines(client, make, year, model):
    engines = {}
    for parts, _ in catalog_links(client, make, year, model):
        if len(parts) >= 5 and parts[4].isdigit():
            engines[parts[4]] = (unquote_plus(parts[3]).upper(), CATALOG + ",".join(parts[:5]))
    return list(engines.values())


def ask(question, default):
    return input(f"{question} [{default}]: ").strip() or default


def main():
    print("اكتب بالإنجليزي، أو اضغط إنتر لاستخدام المثال.\n")
    make = slug(ask("الشركة", "Honda"))
    year = ask("سنة الصنع", "2020")
    model = slug(ask("الموديل", "Civic"))

    try:
        with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as client:
            engines = get_engines(client, make, year, model)
            models = [] if engines else get_models(client, make, year)
    except httpx.HTTPStatusError as error:
        print(f"\nالموقع رفض الطلب (رمز {error.response.status_code}). افتحه من المتصفح:")
        print(CATALOG)
        return
    except httpx.HTTPError as error:
        print(f"\nما قدرت أوصل للموقع: {type(error).__name__}")
        return

    if engines:
        print(f"\nلقيت {len(engines)} محرك. افتح رابط محركك تشوف القطع والأسعار:\n")
        for name, url in engines:
            print(f"- {name}\n  {url}\n")
    elif models:
        print("\nما لقيت هذا الموديل. الموديلات الموجودة لهذي السنة:")
        print(", ".join(models))
    else:
        print("\nما لقيت نتائج. تأكد من اسم الشركة والسنة، أو افتح الموقع من المتصفح:")
        print(CATALOG)


if __name__ == "__main__":
    main()
