"""Optional offline end-to-end smoke test: python -m pip install playwright,
python -m playwright install chromium, python scripts/validate-standalone.py.
Set CHROMIUM_EXECUTABLE to use an existing headless Chromium binary.
Uses only synthetic data and a fresh, isolated browser context.
"""
import csv
import io
import itertools
import json
import math
import os
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

HTML = Path(__file__).resolve().parents[1] / "letterboxd-distribution-designer.html"
KEY = "letterboxd-distribution-preference-state-v3"
TOP = "Include top four in results and CSV"
HEADERS = ["Top Four Position", "Top Four Membership Probability (%)"]
TITLES = ['Alpha, "Quoted"', "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta"]


def fixture(ratings):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Name", "Year", "Rating", "Letterboxd URI"])
    for i, (title, rating) in enumerate(zip(TITLES, ratings)):
        writer.writerow([title, 2000 + i, rating, f"https://letterboxd.com/film/test-{i}/"])
    return {"name": "ratings.csv", "mimeType": "text/csv", "buffer": output.getvalue().encode()}


def read_state(page):
    return page.evaluate("(key) => JSON.parse(localStorage.getItem(key))", KEY)


def wait_state(page, expression):
    page.wait_for_function(
        f"(key) => {{ const s = JSON.parse(localStorage.getItem(key)); return s && ({expression}); }}",
        arg=KEY,
    )
    return read_state(page)


def save_fixture(page, state):
    # Apply on the next page before React hydrates, not before the previous
    # document's pagehide handler flushes its old state.
    page.add_init_script(f"""if (!sessionStorage.getItem('smoke-fixture-loaded')) {{
      localStorage.setItem({json.dumps(KEY)}, JSON.stringify({json.dumps(state)}));
      sessionStorage.setItem('smoke-fixture-loaded', '1');
    }}""")
    page.reload()
    wait_state(page, "s.presetName === 'custom'")
    expect(page.get_by_role("checkbox", name=TOP)).to_be_checked(checked=state.get("includeTopFour", False))


def checkbox(page):
    return page.get_by_role("checkbox", name=TOP)


def pair(page):
    return tuple(page.get_by_role("button", name=f"Choice {side}", exact=False).locator("h3").inner_text() for side in "AB")


def gain(a, b, repeats):
    # Independent implementation of the documented observation and gain formula.
    variance = a["variance"] + b["variance"]
    scale = math.sqrt(0.5 ** 2 + math.pi * variance / 8)
    sigmoid = 1 / (1 + math.exp(-max(-30, min(30, (a["mu"] - b["mu"]) / scale))))
    probability = .05 + .9 * sigmoid
    derivative = .9 * sigmoid * (1 - sigmoid) / scale
    information = derivative ** 2 / (probability * (1 - probability))
    return .5 * math.log1p(information * variance / math.sqrt(1 + repeats))


def verify_best_pair(page, state):
    history = state["history"]
    films = state["films"]
    cooldown = min(30, len(films) * 2)
    eligible = {}
    ages = {}
    for a, b in itertools.combinations(films, 2):
        key = frozenset((a["id"], b["id"]))
        shown = [i for i, m in enumerate(history) if frozenset((m["aId"], m["bId"])) == key]
        repeats = sum(not history[i].get("skipped") for i in shown)
        age = len(history) - shown[-1] if shown else math.inf
        titles = frozenset((a["title"], b["title"]))
        ages[titles] = age
        if age >= cooldown:
            eligible[titles] = gain(a, b, repeats)
    chosen = frozenset(pair(page))
    if eligible:
        assert chosen in eligible
        assert math.isclose(eligible[chosen], max(eligible.values()), rel_tol=1e-12, abs_tol=1e-12)
    else:
        assert ages[chosen] == max(ages.values())


def export(page, enabled):
    with page.expect_download() as download_info:
        page.get_by_role("button", name="Export CSV", exact=True).click()
    download = download_info.value
    assert download.suggested_filename == "letterboxd-updated-ratings.csv"
    with open(download.path(), newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        fields = reader.fieldnames
    assert len(rows) == 8
    assert {r["Title"] for r in rows} == set(TITLES)
    assert [int(r["Rank"]) for r in rows] == list(range(1, 9))
    assert all(float(r["Rank 5th Percentile"]) <= float(r["Rank 95th Percentile"]) for r in rows)
    assert all(r["Tier Probabilities"] for r in rows)
    assert all((h in fields) == enabled for h in HEADERS)
    if enabled:
        assert [r[HEADERS[0]] for r in rows] == ["1", "2", "3", "4", "", "", "", ""]
        assert all(0 <= float(r[HEADERS[1]]) <= 100 for r in rows)
        assert abs(sum(float(r[HEADERS[1]]) for r in rows) - 400) < .5
    return [{k: v for k, v in r.items() if k not in HEADERS} for r in rows]


def main():
    with sync_playwright() as playwright:
        executable = os.environ.get("CHROMIUM_EXECUTABLE")
        args = ["--disable-gpu"]
        browser = playwright.chromium.launch(
            executable_path=executable, headless=True, args=args
        )
        print("Chromium", browser.version, flush=True)
        context = browser.new_context(accept_downloads=True, offline=True, viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.set_default_timeout(10000)
        external, errors = [], []
        page.on("request", lambda r: external.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(HTML.as_uri())
        expect(checkbox(page)).not_to_be_checked()
        expect(page.locator("#quality-target")).to_have_value("90")
        expect(page.locator("#time-budget")).to_have_value("60")
        expect(page.locator("#budget-help")).to_contain_text("estimated information gain")
        page.locator('input[type="file"]').set_input_files(fixture([5, 4, 3.5, 3, 3, "", "", ""]))
        state = wait_state(page, "s.films.length === 8 && s.history.length === 0")
        verify_best_pair(page, state)
        initial_pair = pair(page)
        expect(page.get_by_text("Top-four membership estimate:", exact=False)).to_have_count(0)
        expect(page.get_by_role("heading", name="Your top 4")).to_have_count(0)
        without = export(page, False)
        checkbox(page).check()
        expect(page.get_by_role("heading", name="Your top 4")).to_be_visible()
        expect(page.get_by_text("Top-four membership estimate:", exact=False)).to_have_count(2)
        assert pair(page) == initial_pair
        assert export(page, True) == without
        print("PASS: default-off, opt-in UI, same active pair, real CSV downloads in both modes", flush=True)

        page.reload()
        expect(checkbox(page)).to_be_checked()
        expect(page.get_by_role("heading", name="Your top 4")).to_be_visible()
        assert pair(page) == initial_pair
        page.get_by_role("button", name="Skip pair").click()
        skipped = wait_state(page, "s.history.length === 1 && s.history[0].skipped")
        assert skipped["films"] == state["films"]
        assert frozenset(pair(page)) != frozenset(initial_pair)
        verify_best_pair(page, skipped)
        page.locator("body").click(position={"x": 2, "y": 2})
        page.keyboard.press("ArrowLeft")
        answered = wait_state(page, "s.history.length === 2 && !s.history[1].skipped")
        assert sum(f["games"] for f in answered["films"]) == 2
        verify_best_pair(page, answered)
        page.get_by_role("button", name="Undo", exact=True).click()
        undone = wait_state(page, "s.history.length === 1")
        assert undone["films"] == state["films"]
        assert undone["history"] == skipped["history"]
        page.get_by_role("button", name="Undo", exact=True).click()
        wait_state(page, "s.history.length === 0")
        assert pair(page) == initial_pair
        print("PASS: information-gain maximum, skip cooldown, keyboard answer, undo, reload", flush=True)

        checkbox(page).uncheck()
        page.locator("#quality-target").press("End")
        page.locator("#time-budget").press("Home")
        page.get_by_role("checkbox", name="Half-star steps").uncheck()
        page.get_by_role("checkbox", name="Use imported ratings as a starting point", exact=False).uncheck()
        saved = wait_state(page, "!s.includeTopFour && s.qualityTarget === 99 && s.budgetMinutes === 5 && !s.allowHalfStars && !s.seedFromExistingRatings")
        page.reload()
        expect(checkbox(page)).not_to_be_checked()
        expect(page.locator("#quality-target")).to_have_value("99")
        expect(page.locator("#time-budget")).to_have_value("5")
        expect(page.get_by_role("checkbox", name="Half-star steps")).not_to_be_checked()
        expect(page.get_by_role("checkbox", name="Use imported ratings as a starting point", exact=False)).not_to_be_checked()
        assert read_state(page)["films"] == saved["films"]
        print("PASS: top-four off/on, quality, budget, half-star, seed preference and films persist", flush=True)

        # Import tied films, then load a deliberately single-tier curve fixture.
        page.locator('input[type="file"]').set_input_files(fixture([3] * 8))
        base = wait_state(page, "s.films.length === 8 && s.films.every(f => f.importedRating === 3)")
        base["points"] = [{"x": 0, "y": .0001}, {"x": .4, "y": .0001}, {"x": .5, "y": 3}, {"x": .6, "y": .0001}, {"x": 1, "y": .0001}]
        base["presetName"] = "custom"
        base["includeTopFour"] = False
        save_fixture(page, base)
        expect(page.get_by_text("Your model accuracy targets are reached.", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="Skip pair")).to_be_disabled()
        assert len({r["Assigned Rating"] for r in export(page, False)}) == 1
        checkbox(page).check()
        expect(page.get_by_role("button", name="Skip pair")).to_be_enabled()
        expect(page.get_by_role("heading", name="Your top 4")).to_be_visible()
        export(page, True)
        checkbox(page).uncheck()
        expect(page.get_by_text("Your model accuracy targets are reached.", exact=False)).to_be_visible()
        print("PASS: tier-only target stop; enabling top four resumes; disabling stops; export at stop", flush=True)

        # Restore a wide distribution through the real UI and answer until the
        # minimum five-minute (100-answer) budget is reached.
        page.get_by_role("button", name="Normal", exact=True).click()
        checkbox(page).check()
        wait_state(page, "s.presetName === 'normal' && s.includeTopFour")
        for i in range(100):
            expect(page.get_by_role("button", name="Choice A", exact=False)).to_be_visible()
            page.get_by_role("button", name=f"Choice {'A' if i % 2 == 0 else 'B'}", exact=False).click()
        stopped = wait_state(page, "s.history.filter(m => !m.skipped).length === 100")
        expect(page.get_by_text("Time budget reached.", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="Skip pair")).to_be_disabled()
        expect(page.get_by_role("button", name="Choice A", exact=False)).to_have_count(0)
        export(page, True)
        page.locator("#time-budget").press("ArrowRight")
        expect(page.get_by_role("button", name="Skip pair")).to_be_enabled()
        assert len(wait_state(page, "s.budgetMinutes === 10")["history"]) == len(stopped["history"])
        print("PASS: 100 actual comparisons stop at budget; budget extension resumes; stopped CSV export", flush=True)

        assert not errors, errors
        assert not external, external
        print("PASS: offline file:// execution; no external HTTP requests or uncaught page errors", flush=True)
        context.close()
        browser.close()


if __name__ == "__main__":
    main()
