"""Exercise the actual dashboard, capturing a reproducible browser walkthrough."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def capture():
    frames = Path("frames")
    frames.mkdir(exist_ok=True)
    files = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
        page = browser.new_page(viewport={"width": 1360, "height": 920})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(os.getenv("DEMO_URL", "http://127.0.0.1:18941"))
        page.wait_for_selector("#case option", state="attached")

        def snap(name=None):
            path = frames / f"{len(files)}.png"
            page.screenshot(path=path)
            files.append(path)
            if name:
                page.screenshot(path="docs/" + name + ".png", full_page=True)

        for case in ("LAB-116", "LAB-131", "LAB-143", "LAB-103"):
            page.click("#new")
            page.select_option("#case", case)
            if case == "LAB-143":
                page.fill("#report", "Order processing degraded after deployment")
            if case == "LAB-103":
                snap()
            page.click("#form .primary")
            page.wait_for_selector(".summary", state="visible")
            page.wait_for_function(
                "(x)=>document.querySelector('.summary').textContent.includes(x)",
                arg=case,
            )
            if case == "LAB-116":
                page.wait_for_selector(".summary .Escalated")
                continue
            if case == "LAB-103":
                for _ in range(3):
                    page.wait_for_timeout(410)
                    snap()
            page.wait_for_selector("#approve")
            if case == "LAB-143":
                continue
            if case == "LAB-103":
                snap("investigation")
                for t in ("Tools", "Evidence"):
                    page.get_by_role("button", name=t, exact=True).click()
                    snap("evidence" if t == "Evidence" else None)
                page.get_by_text("Timeline", exact=True).click()
            page.click("#approve")
            page.wait_for_selector(".summary .Resolved")
        snap("verified")
        page.click("#bench")
        snap("evaluation")
        page.click("#dismiss")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()
    return files


def animate(files):
    from PIL import Image

    imgs = [
        Image.open(f).convert("RGB").resize((1020, 690), Image.Resampling.LANCZOS)
        for f in files
    ]
    imgs[0].save(
        "docs/demo.gif",
        save_all=True,
        append_images=imgs[1:],
        duration=[1400, 600, 600, 600, 2100, 1400, 1700, 2200, 2100],
        loop=0,
    )


if __name__ == "__main__":
    animate(capture())
