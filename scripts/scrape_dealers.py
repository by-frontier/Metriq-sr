import html as html_lib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

PODACI_PATH = Path("podaci.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
    "Accept-Language": "sr-RS,sr;q=0.9,en;q=0.8",
}


def fetch_spot_and_fx() -> dict:
    spot = {}
    try:
        r = requests.get("https://api.gold-api.com/price/XAU", headers=HEADERS, timeout=10)
        if r.ok and isinstance(r.json().get("price"), (int, float)):
            spot["xau"] = round(float(r.json()["price"]), 2)
    except Exception:
        pass
    try:
        r = requests.get("https://api.gold-api.com/price/XAG", headers=HEADERS, timeout=10)
        if r.ok and isinstance(r.json().get("price"), (int, float)):
            spot["xag"] = round(float(r.json()["price"]), 2)
    except Exception:
        pass

    try:
        r = requests.get("https://data-asg.goldprice.org/dbXRates/USD", headers=HEADERS, timeout=10)
        if r.ok:
            items = r.json().get("items") or []
            if items:
                it0 = items[0]
                if "xau" not in spot and it0.get("xauPrice"):
                    spot["xau"] = round(float(it0["xauPrice"]), 2)
                if "xag" not in spot and it0.get("xagPrice"):
                    spot["xag"] = round(float(it0["xagPrice"]), 2)
                if it0.get("xauClose"):
                    spot["xauPrev"] = round(float(it0["xauClose"]), 2)
                if it0.get("xagClose"):
                    spot["xagPrev"] = round(float(it0["xagClose"]), 2)
    except Exception:
        pass

    if "xau" not in spot:
        try:
            r = requests.get("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/xau.json", timeout=10)
            if r.ok and r.json().get("xau", {}).get("usd"):
                spot["xau"] = round(float(r.json()["xau"]["usd"]), 2)
        except Exception:
            pass

    if "xag" not in spot:
        try:
            r = requests.get("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/xag.json", timeout=10)
            if r.ok and r.json().get("xag", {}).get("usd"):
                spot["xag"] = round(float(r.json()["xag"]["usd"]), 2)
        except Exception:
            pass

    try:
        r = requests.get("https://open.er-api.com/v6/latest/EUR", headers=HEADERS, timeout=10)
        if r.ok:
            rates = r.json().get("rates") or {}
            if rates.get("USD"):
                spot["eurUsd"] = round(float(rates["USD"]), 4)
            if rates.get("RSD"):
                spot["eurRsd"] = round(float(rates["RSD"]), 2)
            if spot.get("eurUsd") and spot.get("eurRsd"):
                spot["usdRsd"] = round(spot["eurRsd"] / spot["eurUsd"], 2)
    except Exception:
        pass

    return spot


def fetch_market_news(max_items: int = 6) -> list[dict]:
    """Fetch latest gold & silver headlines from Bloomberg & open metals RSS feeds."""
    feeds = [
        ("Bloomberg", "https://news.google.com/rss/search?q=site:bloomberg.com+(gold+OR+silver)+when:7d&hl=en-US&gl=US&ceid=US:en"),
        ("Kitco", "https://news.google.com/rss/search?q=site:kitco.com+(gold+OR+silver)+when:5d&hl=en-US&gl=US&ceid=US:en"),
        ("Berza", "https://news.google.com/rss/search?q=(gold+price+OR+silver+price)+(Fed+OR+COMEX+OR+dollar)+when:3d&hl=en-US&gl=US&ceid=US:en"),
    ]
    items: list[dict] = []
    seen_titles: set[str] = set()

    for default_source, feed_url in feeds:
        if len(items) >= max_items:
            break
        try:
            r = requests.get(feed_url, headers=HEADERS, timeout=12)
            if not r.ok:
                continue
            root = ET.fromstring(r.content)
            for item in root.findall("./channel/item"):
                raw_title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub_raw = (item.findtext("pubDate") or "").strip()
                src_el = item.find("source")
                src_name = (src_el.text or "").strip() if src_el is not None and src_el.text else default_source
                if not raw_title or not link:
                    continue
                # Strip trailing " - Source Name" added by Google News RSS
                clean_title = re.sub(r"\s+[\-–|]\s+[^\-–|]{2,40}$", "", html_lib.unescape(raw_title)).strip()
                norm_key = re.sub(r"\W+", "", clean_title.lower())[:50]
                if not clean_title or norm_key in seen_titles:
                    continue
                seen_titles.add(norm_key)
                if len(clean_title) > 110:
                    clean_title = clean_title[:107].rstrip() + "..."
                time_str = ""
                if pub_raw:
                    m_t = re.search(r"(\d{2}:\d{2})", pub_raw)
                    if m_t:
                        time_str = m_t.group(1)
                if "bloomberg" in src_name.lower():
                    src_name = "Bloomberg"
                elif "kitco" in src_name.lower():
                    src_name = "Kitco"
                items.append({
                    "title": clean_title,
                    "source": src_name[:24],
                    "url": link,
                    "time": time_str,
                })
                if len(items) >= max_items:
                    break
        except Exception:
            continue

    return items


def main():
    data = json.loads(PODACI_PATH.read_text(encoding="utf-8"))

    spot = fetch_spot_and_fx()
    if spot:
        prev_spot = data.get("spot") if isinstance(data.get("spot"), dict) else {}
        prev_spot.update(spot)
        data["spot"] = prev_spot

    now_dt = datetime.now(ZoneInfo("Europe/Belgrade"))
    xau_val = (data.get("spot") or {}).get("xau")
    xag_val = (data.get("spot") or {}).get("xag")
    locked_prev_month = None
    if isinstance(xau_val, (int, float)) and isinstance(xag_val, (int, float)):
        hist = data.get("history") if isinstance(data.get("history"), dict) else {}
        hourly = hist.get("hourly") if isinstance(hist.get("hourly"), list) else []
        daily = hist.get("daily") if isinstance(hist.get("daily"), list) else []

        hour_key = now_dt.strftime("%Y-%m-%dT%H:00")
        hourly = [p for p in hourly if isinstance(p, dict) and p.get("ts") != hour_key]
        hourly.append({"ts": hour_key, "xau": round(float(xau_val), 2), "xag": round(float(xag_val), 2)})
        hourly.sort(key=lambda p: str(p.get("ts", "")))
        hourly = hourly[-72:]

        day_key = now_dt.strftime("%Y-%m-%d")
        daily = [p for p in daily if isinstance(p, dict) and p.get("date") != day_key]
        daily.append({"date": day_key, "xau": round(float(xau_val), 2), "xag": round(float(xag_val), 2)})
        daily.sort(key=lambda p: str(p.get("date", "")))
        daily = daily[-35:]

        monthly = hist.get("monthly") if isinstance(hist.get("monthly"), list) else []
        monthly_map = {}
        for p in monthly:
            if isinstance(p, dict) and p.get("month") and isinstance(p.get("xau"), (int, float)) and isinstance(p.get("xag"), (int, float)):
                monthly_map[str(p.get("month"))] = {
                    "month": str(p.get("month")),
                    "xau": round(float(p.get("xau")), 2),
                    "xag": round(float(p.get("xag")), 2),
                }
        month_key = now_dt.strftime("%Y-%m")
        prev_month_key = (now_dt.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        # On the 1st run of a new month, lock previous month close using goldprice.org xauClose/xagClose
        # (or fill prev_month if it is missing from history.monthly so no gap appears)
        xau_prev = spot.get("xauPrev")
        xag_prev = spot.get("xagPrev")
        if (
            month_key not in monthly_map
            and (now_dt.day == 1 or prev_month_key not in monthly_map)
            and isinstance(xau_prev, (int, float))
            and isinstance(xag_prev, (int, float))
        ):
            monthly_map[prev_month_key] = {
                "month": prev_month_key,
                "xau": round(float(xau_prev), 2),
                "xag": round(float(xag_prev), 2),
            }
            locked_prev_month = f"{prev_month_key} ({round(float(xau_prev), 2)}/{round(float(xag_prev), 2)})"

        monthly_map[month_key] = {
            "month": month_key,
            "xau": round(float(xau_val), 2),
            "xag": round(float(xag_val), 2),
        }
        monthly = [monthly_map[k] for k in sorted(monthly_map.keys())][-36:]

        data["history"] = {"hourly": hourly, "daily": daily, "monthly": monthly}

    news_items = fetch_market_news()
    if news_items:
        data["news"] = news_items

    now_bg = datetime.now(ZoneInfo("Europe/Belgrade")).strftime("%d.%m.%Y %H:%M")
    data["updated"] = now_bg
    PODACI_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if locked_prev_month:
        print("Azurirano:", now_bg, "locked_close:", locked_prev_month, "spot:", spot)
    else:
        print("Azurirano:", now_bg, "spot:", spot)


if __name__ == "__main__":
    main()
