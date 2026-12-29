"""Optional Chrome smoke test against a disposable offline server on port 8722."""

from playwright.sync_api import Route, expect, sync_playwright  # type: ignore[import-not-found]


def check(page):
    page.goto("http://127.0.0.1:8722/")
    button = page.locator("#go:enabled")
    button.wait_for()
    expect(page.locator("#mode")).to_have_text("Offline sample")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    # Delay a new selection and then return an HTML proxy error.
    pending: list[Route] = []
    page.route("**/api/preview?sample=1", lambda route: pending.append(route), times=1)
    with page.expect_request("**/api/preview?sample=1"):
        page.locator("#samples button").nth(1).click()
    expect(page.locator("#tag")).to_be_hidden()
    expect(page.locator("#sweater")).to_be_hidden()
    page.wait_for_function("document.querySelector('#go').disabled")
    pending.pop().fulfill(status=503, content_type="text/html", body="<h1>Gateway down</h1>")
    expect(page.locator("#alert")).to_contain_text("proxy")
    expect(page.locator("#tag")).to_be_hidden()
    button.click()
    expect(page.locator("#guess")).to_contain_text("Tree")

    page.route("**/api/runs", lambda route: pending.append(route), times=1)
    button.click()
    expect(page.locator("#guess")).to_contain_text("Reindeer")
    pending.pop().abort()
    expect(page.locator("#alert")).to_contain_text("retry")
    expect(page.locator("#scores")).not_to_be_visible()
    page.route("**/api/runs", lambda route: pending.append(route), times=1)
    button.click()
    expect(page.locator("#guess")).to_contain_text("Tree")
    expect(page.locator("#guess")).to_contain_text("Reindeer")
    pending.pop().continue_()
    expect(page.locator("#outcome")).to_be_visible()
    expect(page.locator("#scores")).to_contain_text("72/96")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#proof").click()
    expect(page.locator("#details")).to_contain_text("96/96")
    page.keyboard.press("Escape")
    page.reload()
    last = page.locator("#last")
    saved_id = page.evaluate("localStorage.getItem('knitpick-last')")
    page.route("**/api/runs/*", lambda route: route.fulfill(status=503, json={}), times=1)
    last.click()
    expect(page.locator("#alert")).to_be_visible()
    expect(last).to_be_focused()
    assert page.evaluate("localStorage.getItem('knitpick-last')") == saved_id

    # Another tab replaces a missing receipt before the 404 arrives.
    page.evaluate("localStorage.setItem('knitpick-last', 'expired')")
    page.route("**/api/runs/expired", lambda route: pending.append(route), times=1)
    with page.expect_request("**/api/runs/expired"):
        last.click()
    page.evaluate("id => localStorage.setItem('knitpick-last', id)", saved_id)
    pending.pop().fulfill(status=404, json={"error": "Expired receipt."})
    expect(page.locator("#alert")).to_contain_text("Expired")
    expect(last).to_be_focused()
    last.click()
    expect(page.locator("#outcome")).to_be_visible()
    page.evaluate("localStorage.removeItem('knitpick-last')")
    last.click()
    expect(last).to_be_hidden()
    expect(page.locator("#alert")).to_contain_text("no longer")
    expect(page.locator("#again")).to_be_focused()

    page.evaluate("localStorage.setItem('knitpick-last', 'expired')")
    page.reload()
    last.click()
    expect(last).to_be_hidden()
    expect(button).to_be_focused()
    assert page.evaluate("localStorage.getItem('knitpick-last')") is None


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for width in (1440, 390, 320):
            page = browser.new_page(
                viewport={"width": width, "height": 810},
                reduced_motion="reduce" if width < 500 else "no-preference",
            )
            check(page)
            print(f"{width}px offline preview, failure, recovery and saved run passed")
            page.close()
        browser.close()
