"""Screenshot pages of the local instance in light and dark, desktop and phone.

    .venv/bin/python localdev/screens.py / /calendar /login ...
    .venv/bin/python localdev/screens.py --quick /calendar      (light + desktop only)
    .venv/bin/python localdev/screens.py --light /tasks /photos  (light, desktop and phone; --dark likewise)
    .venv/bin/python localdev/screens.py --4k /photos/           (2560x1440 and 3840x2160, light)
    NILAYA_BASE=http://127.0.0.1:8131 NILAYA_SCREENS=/tmp/shots .venv/bin/python localdev/screens.py ...
    (needs: uv pip install --python .venv playwright && .venv/bin/playwright install chromium)

Shoots NILAYA_BASE (default http://127.0.0.1:8000) and writes PNGs to NILAYA_SCREENS (default
localdev/data/screens/) as <page>-<theme>-<size>.png, animations stopped. Logs in as amol / localdev unless the
path is a public page (sign-in, public calendar, countdown, shared album), which are shot signed out. Fails
(exit 1) on any page error.
"""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("NILAYA_BASE", "http://127.0.0.1:8000").rstrip("/")
OUT = Path(os.environ.get("NILAYA_SCREENS") or Path(__file__).resolve().parent / "data" / "screens").resolve()
PUBLIC = re.compile(r"^/(?:login|register|calendar/(?:public|countdown)/|shared/)")
SIZES = {"desktop": (1440, 900), "phone": (390, 844)}


def main(paths, themes=("light", "dark"), sizes=SIZES):
    OUT.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for theme in themes:
            for size, (w, h) in sizes.items():
                for public in (True, False):
                    batch = [x for x in paths if bool(PUBLIC.match(x)) == public]
                    if not batch:
                        continue
                    ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=theme)
                    page = ctx.new_page()
                    page.on("pageerror", lambda e, s=size, t=theme: errors.append(f"[{t}/{s}] JS error: {e}"))
                    if not public:
                        page.goto(BASE + "/login")
                        page.fill("input[name=username]", "amol")
                        page.fill("input[name=password]", "localdev")
                        page.click("button[type=submit]")
                        page.wait_for_url(BASE + "/")
                        page.wait_for_load_state("networkidle")
                    for path in batch:
                        page.goto(BASE + path)
                        page.wait_for_load_state("networkidle")
                        page.wait_for_timeout(300)
                        name = re.sub(r"[^a-z0-9]+", "-", path.strip("/").lower()) or "home"
                        file = OUT / f"{name}-{theme}-{size}.png"
                        page.screenshot(path=str(file), full_page=False, animations="disabled")
                        print(file)
                    ctx.close()
        browser.close()
    for e in errors:
        print(e)
    return errors


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--4k":  # big monitors at scale factor 1 (light only)
        errs = main(args[1:] or ["/"], themes=("light",), sizes={"qhd": (2560, 1440), "4k": (3840, 2160)})
    elif args and args[0] in ("--quick", "--quick-dark"):  # one theme, desktop only
        theme = "dark" if args[0] == "--quick-dark" else "light"
        errs = main(args[1:] or ["/"], themes=(theme,), sizes={"desktop": SIZES["desktop"]})
    elif args and args[0] in ("--light", "--dark"):  # one theme, desktop and phone
        errs = main(args[1:] or ["/"], themes=(args[0][2:],))
    else:
        errs = main(args or ["/"])
    sys.exit(1 if errs else 0)
