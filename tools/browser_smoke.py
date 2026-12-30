"""Browser smoke against an independently started offline server on port 8722.

Run: python tools/browser_smoke.py
"""

import json
import re
from typing import Any

from playwright.sync_api import Page, Request, Route, expect, sync_playwright  # type: ignore[import-not-found]

URL = "http://localhost:8722/"


def check_overflow(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_frames(page: Page, receipt: dict[str, Any]) -> None:
    frames = [
        (name, receipt[key])
        for name, key in (
            ("Original", "original"),
            ("Swapped", "changed"),
            ("Repaired", "repaired"),
        )
        if receipt[key] is not None
    ]
    buttons = page.locator("#steps button")
    expect(buttons).to_have_count(len(frames))
    expect(buttons.last).to_have_attribute("aria-pressed", "true")
    for index, (name, frame) in enumerate(frames):
        percent = int(frame["confidence"] * 100 + 0.5)
        button = buttons.nth(index)
        expect(button).to_have_accessible_name(
            f"{name} {frame['prediction'].capitalize()} {percent}%"
        )
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(page.locator('#steps button[aria-pressed="true"]')).to_have_count(1)
        expect(page.locator("#guess")).to_have_text(
            f"{frame['prediction'].capitalize()} · {percent}%"
        )


def check_review(page: Page, receipt: dict[str, Any]) -> None:
    validation = receipt["validation"]
    expect(page.locator("#scores")).to_contain_text(
        f"{validation['before']}/{validation['total']} → {validation['after']}/{validation['total']}"
    )
    expect(page.locator("#scores")).to_contain_text(f"+{validation['gained']} fixed")
    expect(page.locator("#scores")).to_contain_text(f"-{validation['lost']} broken")
    expect(page.locator("#verdict")).to_have_attribute("data-verdict", receipt["verdict"])
    if receipt["lost"]:
        expect(page.locator("#threads")).to_be_visible()
    else:
        expect(page.locator("#threads")).to_be_hidden()
    expect(page.locator("#audit")).to_contain_text("Separate synthetic audit")
    check_frames(page, receipt)
    check_overflow(page)


def check_loss_explanation(
    page: Page, receipt: dict[str, Any], color: str, motif: str, mistaken: str
) -> None:
    assert receipt["verdict"] == "block" and receipt["lost"] > 0
    summary = page.locator("#summary")
    expect(summary).to_contain_text(re.compile(rf"{color} {motif}[^.]*{mistaken}", re.IGNORECASE))
    expect(summary).to_contain_text(
        re.compile(r"\bkept\b.*\b(?:old|previous|reference) model\b", re.IGNORECASE)
    )
    text = summary.inner_text().lower()
    assert re.search(
        r"\b(?:one|1|each)\b[^.]*\bstitch\b[^.]*\b(?:saved|protected)\b[^.]*\bprediction",
        text,
    )
    assert not re.search(r"stitch[^.]*marks? the sweater", text)


def post_click(
    page: Page, selector: str, requests: list[dict[str, Any]], action: str
) -> dict[str, Any]:
    count = len(requests)
    with page.expect_response(
        lambda response: (
            response.url.endswith("/api/v2/reviews") and response.request.method == "POST"
        )
    ) as response:
        page.locator(selector).click()
    assert len(requests) == count + 1
    assert requests[-1]["action"] == action
    assert response.value.status == 200
    return response.value.json()


def check(page: Page) -> None:
    requests: list[dict[str, Any]] = []

    def record(request: Request) -> None:
        if request.url.endswith("/api/v2/reviews") and request.method == "POST":
            requests.append(request.post_data_json)

    page.on("request", record)
    page.goto(URL)
    button = page.locator("#go:enabled")
    button.wait_for()
    page.evaluate("document.fonts.ready")
    box = button.bounding_box()
    viewport = page.viewport_size
    assert box and viewport
    assert box["x"] >= 10 and box["y"] >= 10
    assert box["x"] + box["width"] <= viewport["width"] - 10
    assert box["y"] + box["height"] <= viewport["height"] - 10
    expect(page.locator("#mode")).to_have_text("Offline sample")
    check_overflow(page)

    # A failed preview after a successful one must replace the old mode badge.
    page.route(
        "**/api/preview?*",
        lambda route: route.fulfill(status=503, json={"error": "Preview unavailable"}),
        times=1,
    )
    page.locator("#samples button").nth(1).click()
    expect(page.locator("#mode")).to_have_text("Preview unavailable")
    page.locator("#samples button").nth(0).click()
    expect(page.locator("#mode")).to_have_text("Offline sample")
    expect(button).to_be_enabled()

    # A failed request must not fabricate a verdict, and retry performs a real POST.
    page.route(
        "**/api/v2/reviews",
        lambda route: route.fulfill(status=503, json={"error": "Please retry."}),
        times=1,
    )
    count = len(requests)
    button.click()
    expect(page.locator("#alert")).to_contain_text("retry")
    assert len(requests) == count + 1
    expect(page.locator("#results")).to_be_hidden()
    expect(page.locator("#last")).to_be_hidden()
    data = post_click(page, "#go", requests, "compare")
    receipt = data["receipt"]
    assert receipt["version"] == 2 and receipt["sample"] == 0
    expect(page.locator("#outcome")).to_be_visible()
    check_review(page, receipt)
    assert receipt["validation"]["before"] == receipt["validation"]["after"]
    assert receipt["validation"]["gained"] == receipt["validation"]["lost"] == 24
    assert receipt["lost"] > 0 and receipt["verdict"] == "block"
    check_loss_explanation(page, receipt, "green", "reindeer", "tree")
    expect(page.locator("#outcome")).to_have_text("Same score. What broke?")
    expect(page.locator("#verdict")).to_have_text("DO NOT SHIP")
    losses = [
        (case, i)
        for case in receipt["cases"]
        for i in range(2)
        if case["before"][i] == case["expected"] and case["after"][i] != case["expected"]
    ]
    assert len(losses) == receipt["lost"]
    for case, i in losses:
        variant = "Swapped" if i else "Original"
        expect(page.locator("#cases")).to_contain_text(f"{variant} {case['expected']}")
    expect(page.locator("#sweater")).to_have_attribute(
        "aria-label", re.compile(rf"{receipt['lost']} broken stitch")
    )

    page.locator("#proof").click()
    expect(page.locator("#info")).to_be_visible()
    with page.expect_download() as download:
        page.locator("#download").click()
    with open(download.value.path(), encoding="utf-8") as stream:
        assert json.load(stream) == receipt
    page.keyboard.press("Escape")
    expect(page.locator("#proof")).to_be_focused()
    page.reload()
    expect(page.locator("#outcome")).to_have_text("Same score. What broke?")
    check_review(page, receipt)

    # A stale tab refreshes the saved decision and allows a subsequent real retry.
    page.route(
        "**/api/v2/reviews",
        lambda route: route.fulfill(status=409, json={"error": "Stale"}),
        times=1,
    )
    count = len(requests)
    page.locator("#shape").click()
    expect(page.locator("#alert")).to_contain_text("refreshed")
    assert len(requests) == count + 1
    expect(page.locator("#verdict")).to_have_text("DO NOT SHIP")
    promoted = post_click(page, "#shape", requests, "shape-only")["receipt"]
    assert promoted["verdict"] == "promote" and promoted["lost"] == 0
    expect(page.locator("#outcome")).to_have_text("Shape holds up.")
    expect(page.locator("#verdict")).to_have_text("PROMOTE")
    check_review(page, promoted)

    # Both blocked comparisons use the same retained shape-only champion.
    for sample, color, motif, mistaken in (
        (0, "red", "tree", "reindeer"),
        (1, "green", "reindeer", "tree"),
    ):
        page.locator("#again").click()
        page.locator("#samples button").nth(sample).click()
        repeated = post_click(page, "#go", requests, "compare")["receipt"]
        assert repeated["sample"] == sample
        check_review(page, repeated)
        check_loss_explanation(page, repeated, color, motif, mistaken)

    reset = post_click(page, "#reset", requests, "reset")
    assert reset["receipt"] is None
    expect(page.locator("#go")).to_be_enabled()
    expect(page.locator("#last")).to_be_hidden()
    page.locator("#samples button").nth(1).click()
    expect(page.locator("#go")).to_be_enabled()
    tree = post_click(page, "#go", requests, "compare")["receipt"]
    assert tree["version"] == 2 and tree["sample"] == 1
    expect(page.locator("#outcome")).to_be_visible()
    check_review(page, tree)
    check_loss_explanation(page, tree, "red", "tree", "reindeer")

    page.locator("#again").click()
    page.locator("#samples button").nth(2).click()
    expect(page.locator("#go")).to_be_enabled()
    trial = post_click(page, "#go", requests, "compare")["receipt"]
    assert trial["version"] == 1 and trial["status"] == "baseline_error"
    expect(page.locator("#outcome")).to_have_text("Wrong from the start.")
    expect(page.locator("#verdict")).to_be_hidden()
    expect(page.locator("#scores")).to_be_empty()
    check_frames(page, trial)
    check_overflow(page)
    saved = page.evaluate("async () => (await fetch('/api/v2/suite')).json()")
    assert saved["receipt"] == tree


def check_lost_response_recovery(page: Page) -> None:
    requests: list[dict[str, Any]] = []

    def record(request: Request) -> None:
        if request.url.endswith("/api/v2/reviews") and request.method == "POST":
            requests.append(request.post_data_json)

    def lose_response(route: Route) -> None:
        response = route.fetch()
        assert response.status == 200
        assert response.json()["revision"] == 1
        route.abort()

    page.on("request", record)
    page.goto(URL)
    expect(page.locator("#go")).to_be_enabled()
    page.route("**/api/v2/reviews", lose_response, times=1)
    page.locator("#go").click()
    expect(page.locator("#alert:visible, #last:visible").first).to_be_visible()
    if not page.locator("#last").is_visible():
        page.locator("#go").click()
    expect(page.locator("#last")).to_contain_text("DO NOT SHIP")
    expect(page.locator("#verdict")).to_have_text("DO NOT SHIP")
    assert len(requests) == 1 and requests[0]["action"] == "compare"
    suite = page.evaluate("async () => (await fetch('/api/v2/suite')).json()")
    assert suite["revision"] == 1 and suite["receipt"]["verdict"] == "block"

    page.context.clear_cookies()
    with page.expect_response(
        lambda response: (
            response.url.endswith("/api/v2/reviews") and response.request.method == "POST"
        )
    ) as missing:
        page.locator("#shape").click()
    assert missing.value.status == 404
    expect(page.locator("#go")).to_be_enabled()
    expect(page.locator("#last")).to_be_hidden()
    expect(page.locator("#results")).to_be_hidden()
    assert len(requests) == 2 and requests[-1]["action"] == "shape-only"


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for width, height in ((1440, 850), (320, 568), (375, 667), (390, 844)):
            page = browser.new_page(
                viewport={"width": width, "height": height},
                reduced_motion="reduce" if width < 500 else "no-preference",
            )
            page_errors: list[str] = []
            page.on("pageerror", lambda error, errors=page_errors: errors.append(str(error)))
            check(page)
            assert not page_errors, f"{width}x{height} page errors: {page_errors}"
            print(f"{width}x{height} offline browser smoke passed")
            page.close()
        context = browser.new_context(viewport={"width": 1440, "height": 850})
        try:
            check_lost_response_recovery(context.new_page())
        finally:
            context.close()
        browser.close()
