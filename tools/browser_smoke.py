"""Optional Chrome smoke test against a disposable offline server on port 8722."""

from playwright.sync_api import Route, expect, sync_playwright  # type: ignore[import-not-found]


def check_frames(page, receipt):
    buttons = page.locator("#steps button")
    frames = [
        (name, receipt[key])
        for name, key in (
            ("Original", "original"),
            ("Swapped", "changed"),
            ("Retrained", "repaired"),
        )
        if receipt[key] is not None
    ]
    expect(buttons).to_have_count(len(frames))
    expect(buttons.last).to_have_attribute("aria-pressed", "true")
    for index, (name, frame) in enumerate(frames):
        button = buttons.nth(index)
        expect(button).to_be_visible()
        percent = int(frame["confidence"] * 100 + 0.5)
        text = f"{name} {frame['prediction'].capitalize()} {percent}%"
        expect(button).to_have_accessible_name(text)
        assert " ".join(button.inner_text().split()) == text
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(page.locator('#steps button[aria-pressed="true"]')).to_have_count(1)
        expect(page.locator("#tagTitle")).to_have_text(
            ("First guess", "Wrong guess", "After retraining")[index]
        )
        expect(page.locator("#guess")).to_have_text(
            f"{frame['prediction'].capitalize()} · {percent}%"
        )


def check_comparison(page):
    results = page.locator("#results")
    expect(results.get_by_role("progressbar", name="Random from all 192")).to_be_visible()
    audit = results.locator("#audit")
    expect(audit).to_be_visible()
    expect(audit).to_contain_text("filtered by design and color")
    expect(audit).to_contain_text("tied the nearest matches at 72/96")


def check(page):
    page.goto("http://127.0.0.1:8722/")
    button = page.locator("#go:enabled")
    button.wait_for()
    page.evaluate("document.fonts.ready")
    box = button.bounding_box()
    assert box and box["x"] >= 0 and box["y"] >= 0
    assert box["x"] + box["width"] <= page.viewport_size["width"]
    assert box["y"] + box["height"] + 5 <= page.viewport_size["height"]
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
    with page.expect_response(
        lambda response: response.url.endswith("/api/runs") and response.request.method == "POST"
    ) as response:
        pending.pop().continue_()
    receipt = response.value.json()
    expect(page.locator("#outcome")).to_be_visible()
    check_frames(page, receipt)
    check_comparison(page)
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
    check_frames(page, receipt)
    check_comparison(page)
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

    # Exercise the other motif, followed by a baseline error after a full comparison.
    for sample in (0, 2):
        if sample == 2:
            page.locator("#again").click()
        page.locator("#samples button").nth(sample).click()
        with page.expect_response(
            lambda response: (
                response.url.endswith("/api/runs") and response.request.method == "POST"
            )
        ) as response:
            button.click()
        run = response.value.json()
        expect(page.locator("#outcome")).to_be_visible()
        check_frames(page, run)
        if sample == 0:
            check_comparison(page)
        else:
            assert run["status"] == "baseline_error"
            expect(page.locator("#scores")).to_be_empty()
            expect(page.locator("#results")).not_to_contain_text("Random from all 192")
            expect(page.locator("#audit")).to_be_hidden()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for width, height in ((1440, 810), (320, 568), (375, 667), (390, 844)):
            page = browser.new_page(
                viewport={"width": width, "height": height},
                reduced_motion="reduce" if width < 500 else "no-preference",
            )
            check(page)
            print(f"{width}px offline preview, failure, recovery and saved run passed")
            page.close()
        browser.close()
