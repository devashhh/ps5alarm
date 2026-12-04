"""MediaMarkt PS5 stock check for GitHub Actions (headless, no login).
Sends a Telegram alert for every product that is available.
Secrets needed: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID."""
import os, re, sys, urllib.parse, urllib.request
from playwright.sync_api import sync_playwright

PRODUCTS = {
    "PS5 Digital + 2 DualSense bundle":
        "https://www.mediamarkt.de/de/product/_sony-playstationr5-digital-edition-2x-dualsenser-wireless-controller-bundle-3020826.html",
    "PS5 + 2 DualSense bundle":
        "https://www.mediamarkt.de/de/product/_sony-playstationr5-2x-dualsenser-wireless-controller-bundle-3020823.html",
    "PS5 Pro 2 TB":
        "https://www.mediamarkt.de/de/product/_sony-playstationr5-pro-2-tb-konsole-3018022.html",
}
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")


def telegram(text):
    if not (TOKEN and CHAT):
        print("[no Telegram secrets set]")
        return
    for _ in range(3):
        try:
            urllib.request.urlopen(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data=urllib.parse.urlencode({"chat_id": CHAT, "text": text}).encode(),
                timeout=30).read()
            return
        except Exception as e:
            print("Telegram failed:", e)


def check(page, url):
    resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
    code = resp.status if resp else 0
    try:
        page.wait_for_selector('[data-test^="mms-cofr-delivery_"], [data-test^="mms-cofr-pickup_"]',
                               timeout=20000)
    except Exception:
        pass
    html = page.content()
    d = re.search(r'data-test="mms-cofr-delivery_([A-Za-z_]+)', html)
    k = re.search(r'data-test="mms-cofr-pickup_([A-Za-z_]+)', html)
    delivery = d.group(1).upper() if d else ""
    pickup = k.group(1).upper() if k else ""
    detail = f"http={code}, delivery={delivery or '?'}, pickup={pickup or '?'}"
    if not (delivery or pickup):
        return "blocked_or_unknown", detail + f", title={page.title()[:60]!r}"
    if not delivery.startswith("NOT") or not pickup.startswith("NOT"):
        return "in_stock", detail
    if pickup != "NOT_AVAILABLE_ANYWHERE":
        return "elsewhere", detail
    return "out_of_stock", detail


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True,
                                args=["--disable-blink-features=AutomationControlled"])
    ctx = browser.new_context(
        locale="de-DE", timezone_id="Europe/Berlin",
        viewport={"width": 1366, "height": 900},
        user_agent=("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"))
    page = ctx.new_page()
    blocked = 0
    for name, url in PRODUCTS.items():
        try:
            status, detail = check(page, url)
        except Exception as e:
            status, detail = "error", str(e)[:120]
        print(f"{name}: {status} ({detail})")
        if status == "in_stock":
            telegram(f"IN STOCK: {name}\nOpen the MediaMarkt app and buy NOW:\n{url}")
        elif status == "elsewhere":
            telegram(f"In stock in ANOTHER store: {name}\nCheck the Hamburg stores in the app:\n{url}")
        elif status in ("blocked_or_unknown", "error"):
            blocked += 1
    browser.close()
    if blocked == len(PRODUCTS):
        print("::warning::All pages blocked or unreadable - MediaMarkt is likely blocking GitHub.")
        if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and os.environ.get("NOTIFY_BLOCKED"):
            telegram("PS5 cloud check: MediaMarkt blocked GitHub.")
