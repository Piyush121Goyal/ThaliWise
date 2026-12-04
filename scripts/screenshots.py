"""Capture demo screenshots of the running app (python screenshots.py <out_dir>)."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots")
OUT.mkdir(parents=True, exist_ok=True)
URL = "http://127.0.0.1:8000"


# Full-page captures: let the pinned bottom action bar sit at the end of the page instead of mid-image.
UNPIN = "div.fixed.bottom-0{position:relative!important} header.sticky{position:relative!important}"


def form_shot(page, name):
    """The two form cards only (the landing hero above them has its own desktop shot)."""
    page.add_style_tag(content=UNPIN)
    page.wait_for_timeout(400)
    page.locator("#plan-form").screenshot(path=str(OUT / f"{name}.png"))
    print("saved", name)


def shot(page, name, full=False):
    if full:
        page.add_style_tag(content=UNPIN)
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
    print("saved", name)


with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 412, "height": 860}, device_scale_factor=2, locale="hi-IN")
    page = ctx.new_page()
    for h in page.request.get(URL + "/api/households").json():   # start from an empty counsellor list
        page.request.delete(f"{URL}/api/households/{h['id']}")
    page.goto(URL)
    shot(page, "01_consent_hi")
    page.click("[data-testid=agree]")
    form_shot(page, "02_form_hi")

    # English, PDS on, budget 900
    page.click("[data-testid=lang-btn]")
    page.fill("[data-testid=budget]", "900")
    page.click("label:has([data-testid=pds])")
    form_shot(page, "03_form_en_pds")
    page.click("[data-testid=make-plan]")
    page.wait_for_selector("[role=status]")
    page.screenshot(path=str(OUT / "03b_loading_en.png"))   # immediately: template plans return in ~2 s
    page.wait_for_selector("[data-testid=status]", timeout=240000)
    shot(page, "04_result_budget_limited_en")
    page.click("[data-testid=tab-nutrients]")
    shot(page, "05_nutrients_budget_limited_en", full=True)
    page.click("[data-testid=tab-shop]")
    shot(page, "06_shopping_pds_en", full=True)

    # Back, budget 1600 no PDS -> optimal, Hindi
    page.click("text=← Back")
    page.click("label:has([data-testid=pds])")
    page.fill("[data-testid=budget]", "1600")
    page.click("[data-testid=lang-btn]")
    page.click("[data-testid=make-plan]")
    page.wait_for_selector("[data-testid=status]", timeout=240000)
    shot(page, "07_result_optimal_hi")
    page.click("[data-testid=tab-nutrients]")
    shot(page, "08_nutrients_optimal_hi", full=True)
    page.click("[data-testid=tab-plan]")
    page.locator("text=कैसे बनाएँ").nth(1).click()
    page.locator("[data-testid=meal-card]").first.scroll_into_view_if_needed()
    shot(page, "09_mealplan_hi", full=True)
    page.click("[data-testid=tab-shop]")
    shot(page, "10_shopping_hi", full=True)
    page.click("text=परिवार सहेजें")
    page.wait_for_timeout(500)

    # counsellor mode
    page.locator("[data-testid=counsellor-btn]:visible").click()
    page.wait_for_selector("[data-testid=households]")
    shot(page, "11_counsellor_hi")

    # Desktop + API docs
    d = b.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
    dp = d.new_page()
    dp.goto(URL)
    dp.click("[data-testid=agree]")
    shot(dp, "00_landing_desktop")
    shot(dp, "13_desktop_form", full=True)
    dp.fill("[data-testid=budget]", "1600")
    dp.click("[data-testid=make-plan]")
    dp.wait_for_selector("[data-testid=status]", timeout=240000)
    shot(dp, "14_desktop_result", full=True)
    dp.click("[data-testid=tab-shop]")
    shot(dp, "15_desktop_shopping", full=True)
    try:  # Swagger UI loads from a CDN; keep the previous image if it is unreachable
        dp.goto(URL + "/docs")
        dp.wait_for_selector(".opblock", timeout=20000)
        shot(dp, "12_api_docs")
    except Exception as e:
        print("api docs skipped:", type(e).__name__)
    b.close()
