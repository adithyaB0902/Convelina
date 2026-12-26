"""Browser walk-through with screenshots. Server must be running: PYTHONPATH=. python3 tests/ui_check.py OUTDIR"""
import sys, uuid
from playwright.sync_api import sync_playwright
from app.pg import Connection
out, base, run, errs = sys.argv[1], "http://127.0.0.1:8000", uuid.uuid4().hex[:6], []
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
    pg.on("console", lambda m: m.type == "error" and errs.append(m.text)); pg.on("pageerror", lambda e: errs.append(str(e)))
    def signin(email):
        pg.click("#pubSign"); pg.fill("#email", email); pg.click("#send"); pg.locator("#code").wait_for(); pg.click("#verify")
    def no_overflow(): assert not pg.evaluate("document.documentElement.scrollWidth > window.innerWidth"), "page scrolls sideways"
    pg.goto(base); pg.fill("#na", "Kamesh G"); pg.fill("#nb", "Kamesh Gurusamy"); pg.click("#quick"); pg.locator("#qout mark").first.wait_for()
    pg.screenshot(path=f"{out}/home.png", full_page=True)
    pg.click("#pubGuide"); pg.fill("#gsearch", "voter"); pg.click("#g_voter summary"); pg.screenshot(path=f"{out}/guide.png", full_page=True)
    pg.set_viewport_size({"width": 390, "height": 800}); no_overflow(); pg.screenshot(path=f"{out}/guide_phone.png"); pg.set_viewport_size({"width": 1100, "height": 900})
    pg.click("#pubSeal"); pg.locator("#qr").wait_for(); pg.click("#pubCheck")
    pg.set_viewport_size({"width": 390, "height": 800}); pg.select_option("#lang", "1"); pg.locator("#na").wait_for(); no_overflow()
    pg.screenshot(path=f"{out}/tamil.png"); pg.select_option("#lang", "2"); no_overflow()
    pg.select_option("#lang", "0"); pg.set_viewport_size({"width": 1100, "height": 900})
    signin(f"ui-{run}@example.test"); pg.locator("#upload").wait_for()
    for i, n in enumerate(["marksheet", "pan", "aadhaar", "voter"]):
        pg.set_input_files("#file", f"samples/{n}.png"); pg.click("#upload"); pg.locator("table tr").nth(i + 1).wait_for()
    pg.click("#tabDiff"); pg.click("#compare"); pg.locator(".card").first.wait_for()
    card = pg.locator(".card", has_text="initial expansion").first
    card.locator(".prepare").click(); card.locator("select[id^=right]").select_option(index=1)
    for n, v in [("declarant_name", "Kamesh G"), ("parent_name", "Gurusamy"), ("address", "1 Test Street"), ("place", "Chennai")]:
        card.locator(f"input[name={n}]").fill(v)
    card.locator(".create").click()
    with pg.expect_download(): card.get_by_text("Download PDF").click()
    pg.click("#tabPlan"); pg.click("#makeplan"); pg.locator("ol.plan li").first.wait_for(); pg.screenshot(path=f"{out}/plan.png", full_page=True)
    assert pg.locator("table.fill").count() >= 1
    pg.click("#tabAsk"); pg.fill("#q", "which form do I use to correct PAN"); pg.click("#ask"); pg.locator("text=checked 2026").wait_for()
    pg.click("#tabReview"); pg.click("#submit"); pg.locator("text=awaiting decision").wait_for()
    pg.click("#tabData"); pg.locator("#erase").wait_for()
    with pg.expect_download(): pg.click("#export")
    pg.click("#out"); pg.locator("#pubSign").wait_for()
    off = f"uioff-{run}@example.test"; signin(off); pg.locator("#upload").wait_for(); pg.click("#out"); pg.locator("#pubSign").wait_for()
    a = Connection("host=127.0.0.1 port=5433 dbname=convelina user=postgres"); a.execute("UPDATE users SET role='officer' WHERE email=$1", off); a.close()
    signin(off); pg.locator("text=Review queue").wait_for(); pg.locator("button.claim").last.click(); pg.locator("button.open").first.click()
    pg.fill("#notes", "Checked"); pg.screenshot(path=f"{out}/officer.png", full_page=True)
    assert "[object" not in pg.inner_text("body")
    pg.locator("button.approved").click(); pg.locator("text=Decision recorded").wait_for()
    pg.click("#audit"); pg.locator("text=Chain intact").wait_for()
    pg.click("#cp"); pg.locator("text=/checkpoint stored|not reachable/").wait_for()
    # field check: make a sealed draft through the API, then verify it with the network off
    import requests
    from tests.test_future import OFFLINE
    from tests.test_e2e import login, upload
    h, _ = login("field"); upload(h, "marksheet.png"); upload(h, "pan.png")
    c = next(c for c in requests.post(base + "/api/v1/compare", headers=h).json()["conflicts"] if c["category"] == "INITIAL_EXPANSION")
    ans = {"declarant_name": "K", "parent_name": "G", "address": "a", "place": "p", "correct_value": c["val_a"]}
    qr = requests.post(base + "/api/v1/drafts", headers=h, json={"conflict_id": c["id"], "template": "one_and_same", "answers": ans}).json()["qr"]
    ctx = b.new_context(viewport={"width": 390, "height": 800}); f = ctx.new_page(); f.on("pageerror", lambda e: errs.append(str(e)))
    f.goto(base + "/static/verify.html"); f.locator("text=signing key(s) ready").wait_for()
    f.evaluate("navigator.serviceWorker.ready.then(() => true)"); f.reload(); f.locator("text=signing key(s) ready").wait_for()
    ctx.set_offline(True); f.reload(); f.locator("text=Offline:").wait_for()
    f.fill("#qrt", qr); f.click("#check"); f.locator("text=Seal is valid").wait_for(); f.screenshot(path=f"{out}/field.png", full_page=True)
    f.fill("#qrt", qr.replace("one_and_same", "epfo_joint")); f.click("#check"); f.locator("text=NOT valid").wait_for()
    assert not f.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    b.close()
print("browser errors:", errs)
