"""
smoke_ui.py - CI-only check of the PACKAGED app. Opens the running server in a headless browser, loads the
sample files, clicks Scan and saves screenshots. Exits non-zero if the UI does not come up.
Run by .github/workflows/smoke-test.yml (not needed for normal use).
"""
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8765"

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    page.goto(URL, timeout=120_000)
    page.get_by_text("Your Personal Digital Organizer").first.wait_for(timeout=120_000)
    page.screenshot(path="shot1_home.png")
    page.get_by_role("button", name="Load sample messy files").click()
    page.wait_for_timeout(3000)
    page.get_by_role("button", name="Scan folder").click()
    page.get_by_text("Files found").first.wait_for(timeout=120_000)
    page.wait_for_timeout(2000)
    page.screenshot(path="shot2_scan.png", full_page=True)
    browser.close()
print("SMOKE OK: packaged app started, sample files scanned")
