"""Clicks through the website and the demo like a visitor, on a computer and a phone.

pip install playwright && playwright install chromium
python tests/browser/walk.py http://localhost:8000
"""

import sys

from playwright.sync_api import expect, sync_playwright

SITE = sys.argv[1]
SIZES = {"computer": (1440, 900), "phone": (390, 844), "small phone": (320, 640)}


def walk(page) -> None:
    def fits(name: str) -> None:
        extra = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert extra <= 0, f"{name} is {extra}px too wide"

    page.goto(SITE)
    fits("website")
    expect(page.locator("#verdict")).to_contain_text("Needs review")
    for _ in range(7):
        page.get_by_label("One more arrived").click()
    expect(page.locator("#verdict")).to_contain_text("Passed")

    page.get_by_text("Try it with sample bills").click()
    expect(page.locator(".waiting-tile li")).to_have_count(3)
    fits("overview")
    page.locator(".waiting-tile li a").first.click()
    expect(page.locator(".comparison")).to_be_visible()
    fits("bill")
    page.locator(".dock").get_by_text("Bills").click()
    page.get_by_placeholder("Supplier or number").fill("hardware")
    expect(page).to_have_url(f"{SITE}/app/invoices?find=hardware")
    expect(page.locator(".rows li").first).to_contain_text("Hardware")
    fits("list")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        problems: list[str] = []
        page.on("pageerror", lambda error, found=problems: found.append(str(error)))
        walk(page)
        assert not problems, f"{name}: {problems}"
        print(f"{name}: fine")
    browser.close()
