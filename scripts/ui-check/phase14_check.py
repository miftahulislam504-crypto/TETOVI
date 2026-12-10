"""Phase 14 browser check at phone size (390x844, headless Chromium): the stepper, and scenes moved, added, deleted.
See seed.py for how to start it. Exit code 1 if any check fails or the page logs an error."""
import sys, re, json
from playwright.sync_api import sync_playwright
A, B = sys.argv[1], sys.argv[2]
BASE = "http://localhost:3000"
errors, results = [], []
def ok(name, cond, extra=""):
    results.append((name, bool(cond), extra)); print(("PASS " if cond else "FAIL ") + name, extra)
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
    # a draft project: nothing but the story is open
    page.goto(f"{BASE}/projects/{B}"); page.wait_for_selector("nav[aria-label='Project steps']", timeout=60000)
    labels = page.locator("nav[aria-label='Project steps'] li").all_inner_texts()
    ok("stepper has five steps", len(labels) == 5, str(labels))
    locked = page.locator("nav[aria-label='Project steps'] [aria-disabled='true']").count()
    ok("draft: voice, visuals and video are locked", locked == 3, f"locked={locked}")
    ok("draft: says what to do next", "Analyze the story" in page.locator("nav[aria-label='Project steps'] [role=status]").inner_text())
    # the analyzed project
    page.goto(f"{BASE}/projects/{A}"); page.wait_for_selector("text=Scenes", timeout=60000)
    steps = page.locator("nav[aria-label='Project steps']")
    ok("analyzed: storyboard step is ready", "ready" in steps.locator("li").nth(1).inner_text(), steps.locator("li").nth(1).inner_text())
    ok("analyzed: voice and video are locked until approval", steps.locator("[aria-disabled='true']").count() == 2)
    ok("analyzed: visuals are open", steps.locator("a").filter(has_text="Visuals").count() == 1)
    scenes = page.locator("section#step-storyboard ol > li")
    n0 = scenes.count(); ok("12 scenes to start", n0 == 12, str(n0))
    body = lambda i: scenes.nth(i).locator("div.min-w-0 p.font-serif, div.min-w-0 li.font-serif").first.inner_text()
    first_title, second_title = body(0), body(1)
    ok("the first two scenes can be told apart by their words", first_title != second_title)
    # move scene 1 down
    ok("first scene cannot move up", scenes.nth(0).get_by_role("button", name=re.compile("Move up scene 1")).is_disabled())
    scenes.nth(0).get_by_role("button", name="Move down").click()
    page.wait_for_function("(t) => document.querySelectorAll('section#step-storyboard ol > li')[0].querySelector('div.min-w-0 .font-serif').innerText !== t", arg=first_title, timeout=15000)
    ok("moved down: the second scene is now first", body(0) == second_title)
    page.wait_for_selector("text=in a different order", timeout=15000)
    ok("the gate says the story is in a different order", True)
    ok("stepper asks for attention", "needs you" in steps.locator("li").nth(1).inner_text())
    scenes.nth(1).get_by_role("button", name="Move up").click()
    page.wait_for_function("(t) => document.querySelectorAll('section#step-storyboard ol > li')[0].querySelector('div.min-w-0 .font-serif').innerText === t", arg=first_title, timeout=15000)
    page.wait_for_selector("text=in a different order", state="detached", timeout=15000)
    ok("moved back: nothing to fix", "ready" in steps.locator("li").nth(1).inner_text())
    # add a scene
    scenes.nth(0).get_by_role("button", name="Add a scene after this").click()
    ok("add form shows", page.get_by_label("Narration").count() >= 1)
    add_btn = scenes.nth(0).get_by_role("button", name="Add scene", exact=True)
    ok("add is disabled until there are words", add_btn.is_disabled())
    scenes.nth(0).get_by_label("Narration").fill("Hello there, this is my own line.")
    scenes.nth(0).get_by_label("Title (optional)").fill("My scene")
    add_btn.click()
    page.wait_for_function("document.querySelectorAll('section#step-storyboard ol > li').length === 13", timeout=15000)
    ok("a scene was added right after the first", scenes.nth(1).locator("h4").inner_text() == "My scene")
    ok("its narration is the person's own words", "Hello there, this is my own line." in scenes.nth(1).inner_text())
    page.wait_for_selector("text=not in the story", timeout=15000)
    ok("the gate says the added words are not in the story", True)
    # delete it again, with a confirmation first
    scenes.nth(1).get_by_role("button", name="Delete scene").click()
    ok("deleting asks first", scenes.nth(1).get_by_text("Delete this scene?").count() == 1)
    scenes.nth(1).get_by_role("button", name="Keep it").click()
    ok("keeping it changes nothing", scenes.count() == 13)
    scenes.nth(1).get_by_role("button", name="Delete scene").click()
    scenes.nth(1).get_by_role("button", name="Yes, delete").click()
    page.wait_for_function("document.querySelectorAll('section#step-storyboard ol > li').length === 12", timeout=15000)
    page.wait_for_selector("text=not in the story", state="detached", timeout=15000)
    ok("deleted: back to 12 scenes and no problems", True)
    # approve: voice and video open
    page.get_by_role("button", name="Approve storyboard").click()
    page.wait_for_selector("text=Approved.", timeout=15000)
    ok("after approval nothing is locked", steps.locator("[aria-disabled='true']").count() == 0)
    ok("storyboard step is done", "done" in steps.locator("li").nth(1).inner_text())
    # a step link scrolls to its section
    steps.locator("a").filter(has_text="Video").click()
    page.wait_for_function("location.hash === '#step-video'")
    ok("a step links to its section", page.locator("#step-video").count() == 1)
    # no horizontal scroll of the page on a phone
    wide = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
    ok("the page does not scroll sideways", not wide)
    browser.close()
failed = [r for r in results if not r[1]]
print("\nconsole/page errors:", len(errors)); [print("  ", e[:200]) for e in errors[:8]]
print(f"{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed or errors else 0)
