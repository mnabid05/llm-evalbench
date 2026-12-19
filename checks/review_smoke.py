"""CI-only contract test for a synthetic report served from memory."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def exercise(page, width):
    page.set_viewport_size({"width": width, "height": 840})
    page.goto("https://review.invalid/")
    expect(page.get_by_role("heading", name="1 of 2 candidates passed")).to_be_visible()
    expect(page.locator("output")).to_have_text("12 of 12 cases")
    expect(page.locator(".card")).to_have_count(3)
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.get_by_label("Outcome").select_option("regressed")
    expect(page.locator(".case:visible")).to_have_count(2)
    page.get_by_label("Tag").select_option("critical")
    expect(page.locator(".case:visible")).to_have_count(1)
    page.get_by_role("button", name="Expand all").click()
    expect(page.locator(".case:visible .answers")).to_contain_text("Friday")
    expect(page.locator(".case:visible .answers")).to_contain_text("UNKNOWN")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Collapse all").click()
    page.get_by_label("Search case IDs").fill("absent")
    expect(page.locator("#empty")).to_be_visible()
    page.get_by_role("button", name="Reset").click()
    expect(page.locator(".case:visible")).to_have_count(12)
    page.get_by_label("Search case IDs").fill("INVO")
    expect(page.locator(".case:visible")).to_have_count(1)
    page.locator(".case:visible summary").click()
    expect(page.locator(".case:visible .answers")).to_contain_text("0038")
    page.locator(".slices summary").click()
    expect(page.locator(".slices table")).to_contain_text("critical")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")


if __name__ == "__main__":
    html = Path("runs/demo/index.html").read_text(encoding="utf-8")
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome")
        for size in (1280, 375):
            page = browser.new_page()
            errors, external = [], []
            page.on("pageerror", lambda exc: errors.append(str(exc)))

            def serve(route):
                if route.request.url == "https://review.invalid/":
                    route.fulfill(content_type="text/html; charset=utf-8", body=html)
                else:
                    external.append(route.request.url)
                    route.abort()

            page.route("**/*", serve)
            exercise(page, size)
            assert not errors, errors
            assert not external, external
            print(f"{size}px · filters, evidence, layout and network isolation passed")
            page.close()
        browser.close()
