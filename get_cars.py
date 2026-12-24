#!/usr/bin/env python3
"""
يجمع بيانات وصور هوندا أكورد (2002-2026) وتويوتا لاندكروزر (1998-2026).

- البيانات: محركات كل سنة وأقسام قطعها وروابطها، من صفحات كتالوج RockAuto العامة.
- الصور: صور السيارات نفسها لكل جيل، من ويكيميديا كومنز، مع اسم المصور والرخصة.

صور القطع في RockAuto لا تُنزَّل، لأن ملف robots.txt عندهم يمنع البرامج من مجلدها.
يمشي ببطء، ويتوقف إذا رفضه الموقع، ولا يتخطى أي حماية.
إذا توقف، شغّله مرة ثانية ويكمل من آخر سنة وصل لها.

التشغيل:  python get_cars.py
"""

import csv
import json
import re
import shutil
import time
from pathlib import Path
from urllib.parse import unquote_plus, urljoin
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

SITE = "https://www.rockauto.com"
CATALOG = SITE + "/en/catalog/"
COMMONS = "https://commons.wikimedia.org/w/api.php"
AGENT = "rockauto-personal-lookup/1.0 (personal use)"
PAGE_DELAY = 4  # ثواني بين كل صفحة وصفحة
IMAGE_DELAY = 1
IMAGES_PER_GENERATION = 12

OUT = Path("cars_data")
PROGRESS = OUT / "progress.json"

CARS = [
    ("Honda Accord", "honda", "accord", range(2002, 2027)),
    ("Toyota Land Cruiser", "toyota", "land+cruiser", range(1998, 2027)),
]

# (المجلد، تصنيف كومنز، بحث بديل إذا التصنيف فاضي)
GENERATIONS = [
    ("accord_1998-2002", "Honda Accord (1997, North America)", "Honda Accord 2002 sedan"),
    ("accord_2003-2007", "Honda Accord (2002, North America)", "Honda Accord 2005 sedan"),
    ("accord_2008-2012", "Honda Accord (2007, North America)", "Honda Accord 2010 sedan"),
    ("accord_2013-2017", "Honda Accord (2013, North America)", "Honda Accord 2015 sedan"),
    ("accord_2018-2022", "Honda Accord (2017)", "Honda Accord 2019 sedan"),
    ("accord_2023-2026", "Honda Accord (2022)", "Honda Accord 2023 sedan"),
    ("landcruiser_100_1998-2007", "Toyota Land Cruiser (J100)", "Toyota Land Cruiser J100"),
    ("landcruiser_200_2008-2021", "Toyota Land Cruiser (J200)", "Toyota Land Cruiser J200"),
    ("landcruiser_300_2022-2026", "Toyota Land Cruiser (J300)", "Toyota Land Cruiser J300"),
]


class Blocked(Exception):
    """الموقع رفض الطلب، فنتوقف ولا نحاول نتخطاه."""


def load_robots(client):
    response = client.get(SITE + "/robots.txt")
    if response.status_code != 200:
        raise Blocked(f"ما قدرت أقرأ robots.txt (رمز {response.status_code})")
    robots = RobotFileParser()
    robots.parse(response.text.splitlines())
    return robots


def child_links(client, robots, *steps):
    """الروابط المتفرعة من صفحة في الكتالوج، كل رابط مقسوم إلى أجزائه."""
    path = ",".join(steps)
    url = CATALOG + path
    if not robots.can_fetch(AGENT, url):
        raise Blocked("robots.txt يمنع هذه الصفحة")
    time.sleep(PAGE_DELAY)
    response = client.get(url)
    if response.status_code == 404:
        return []
    if response.status_code != 200:
        raise Blocked(f"رمز {response.status_code}")

    prefix = (url + ",").lower()
    found = []
    for link in BeautifulSoup(response.text, "html.parser").find_all("a", href=True):
        full = urljoin(CATALOG, link["href"])
        if full.lower().startswith(prefix):
            found.append(full[len(CATALOG):].split(","))
    if not found and "captcha" in (str(response.url) + response.text).lower():
        raise Blocked("طلع اختبار كابتشا")
    return found


def fetch_year(client, robots, car, make, model, year):
    engines = {}
    for parts in child_links(client, robots, make, str(year), model):
        if len(parts) >= 5 and parts[4].isdigit():
            engines[parts[4]] = parts[:5]

    rows = []
    for steps in engines.values():
        engine = unquote_plus(steps[3]).upper()
        sections = {}
        for parts in child_links(client, robots, *steps):
            if len(parts) >= 6:
                sections[parts[5].lower()] = parts[:6]
        if not sections:
            rows.append([car, year, engine, "", CATALOG + ",".join(steps)])
        for parts in sections.values():
            rows.append([car, year, engine, unquote_plus(parts[5]).title(), CATALOG + ",".join(parts)])
    return rows


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def collect_data(client):
    done = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {}
    try:
        robots = load_robots(client)
        for car, make, model, years in CARS:
            for year in years:
                key = f"{car} {year}"
                if done.get(key):
                    continue
                rows = fetch_year(client, robots, car, make, model, year)
                done[key] = rows
                PROGRESS.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
                engines = len({row[2] for row in rows})
                print(f"  {key}: " + (f"{engines} محرك" if rows else "غير موجودة في الكتالوج"))
    except Blocked as reason:
        print(f"\n  RockAuto أوقف الطلبات: {reason}. جرّب بعد كم ساعة ويكمل من نفس المكان.")
    except httpx.HTTPError as error:
        print(f"\n  انقطع الاتصال مع RockAuto: {type(error).__name__}. شغّله مرة ثانية ويكمل.")

    rows = [row for car, _, _, years in CARS for y in years for row in done.get(f"{car} {y}", [])]
    write_csv(OUT / "data.csv", ["السيارة", "السنة", "المحرك", "قسم القطع", "الرابط"], rows)
    return len(rows)


def commons_get(client, url, params=None):
    """طلب من ويكيميديا. إذا قال الموقع انتظر، ننتظر المدة اللي يحددها."""
    for attempt in range(4):
        time.sleep(IMAGE_DELAY)
        response = client.get(url, params=params)
        if response.status_code != 429 or attempt == 3:
            break
        wait = response.headers.get("retry-after", "")
        wait = (int(wait) if wait.isdigit() else 60) + 1
        if wait > 90:
            break
        print(f"  ويكيميديا طلبت الانتظار {wait} ثانية...")
        time.sleep(wait)
    if response.status_code == 429:
        raise Blocked("ويكيميديا طلبت انتظار أطول")
    return response


def find_images(client, query, word):
    response = commons_get(client, COMMONS, {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{query} intitle:{word} filetype:bitmap", "gsrnamespace": 6,
        "gsrlimit": IMAGES_PER_GENERATION, "prop": "imageinfo",
        "iiprop": "url|mime|extmetadata", "iiurlwidth": 1280,
        "iiextmetadatafilter": "Artist|LicenseShortName",
    })
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", {}).values()
    pages = sorted(pages, key=lambda page: page.get("index", 0))
    return [(p["title"], p["imageinfo"][0]) for p in pages if p.get("imageinfo")]


def plain(info, field):
    value = info.get("extmetadata", {}).get(field, {}).get("value", "")
    return BeautifulSoup(str(value), "html.parser").get_text(" ", strip=True)


def collect_images(client):
    credits = []
    for folder, category, fallback in GENERATIONS:
        target = OUT / "images" / folder
        target.mkdir(parents=True, exist_ok=True)
        saved = 0
        try:
            word = "Accord" if folder.startswith("accord") else "Cruiser"
            images = find_images(client, f'deepcat:"{category}"', word) or find_images(client, fallback, word)
            for title, info in images:
                name = re.sub(r"[^\w.-]+", "_", title.removeprefix("File:"))
                stem = name.rpartition(".")[0][:80] or "image"
                extension = ".png" if info.get("mime") == "image/png" else ".jpg"
                path = target / (stem + extension)
                if not path.exists():
                    response = commons_get(client, info.get("thumburl") or info["url"])
                    if response.status_code != 200:
                        print(f"  تعذّر تنزيل صورة (رمز {response.status_code})")
                        continue
                    path.write_bytes(response.content)
                saved += 1
                credits.append([
                    f"{folder}/{path.name}", plain(info, "Artist"),
                    plain(info, "LicenseShortName"), info.get("descriptionurl", ""),
                ])
        except Blocked as reason:
            print(f"  توقفت الصور: {reason}. شغّل الملف لاحقًا ويكمل الباقي.")
            break
        except httpx.HTTPError as error:
            print(f"  مشكلة اتصال في {folder}: {type(error).__name__}")
        print(f"  {folder}: {saved} صورة")
    write_csv(OUT / "image_credits.csv", ["الصورة", "المصور", "الرخصة", "المصدر"], credits)
    return len(credits)


def main():
    OUT.mkdir(exist_ok=True)
    with httpx.Client(headers={"User-Agent": AGENT}, timeout=60, follow_redirects=True) as client:
        print("1) الصور من ويكيميديا كومنز:")
        images = collect_images(client)
        print("\n2) البيانات من RockAuto (تاخذ وقت لأنها تمشي ببطء):")
        rows = collect_data(client)
    shutil.make_archive("cars_data", "zip", OUT)
    print(f"\nانتهى: {images} صورة و {rows} سطر بيانات.")
    print("كل شي في ملف cars_data.zip. اضغط عليه مطوّل في قائمة الملفات واختر Download.")


if __name__ == "__main__":
    main()
