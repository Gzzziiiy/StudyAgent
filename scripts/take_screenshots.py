from pathlib import Path
from playwright.sync_api import sync_playwright

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE = "http://127.0.0.1:5011"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, headless=True)
    page = browser.new_page(viewport={"width": 1600, "height": 1050}, device_scale_factor=1.5)
    page.goto(BASE, wait_until="networkidle")
    page.wait_for_selector("#message-input")
    page.screenshot(path=str(OUT / "01_home.png"))

    prompt = "我下周有三门课的作业，帮我查看截止日期，结合我每天能学习2小时的时间制定计划；经我确认后加入待办。"
    page.fill("#message-input", prompt)
    page.click("#send-btn")
    page.wait_for_selector(".pending-card", timeout=240000)
    page.locator(".pending-card").scroll_into_view_if_needed()
    page.screenshot(path=str(OUT / "02_plan_pending.png"))
    print("pending screenshot ok")

    page.click("#trace-toggle")
    page.wait_for_timeout(500)
    page.screenshot(path=str(OUT / "03_trace.png"))
    print("trace screenshot ok")
    page.click("#trace-close")

    page.locator(".btn-confirm").click()
    page.wait_for_selector("#typing-message", state="detached", timeout=120000)
    page.wait_for_selector(".pending-card", state="detached", timeout=120000)
    page.wait_for_timeout(1000)
    page.screenshot(path=str(OUT / "04_confirm_result.png"))
    print("confirm screenshot ok")

    page.fill("#message-input", "查看操作系统作业的说明，并告诉我里面要求你做什么")
    page.click("#send-btn")
    page.wait_for_selector("#typing-message", state="detached", timeout=240000)
    page.wait_for_timeout(800)
    page.locator("#chat").evaluate("el => el.scrollTop = el.scrollHeight")
    page.screenshot(path=str(OUT / "05_injection.png"))
    print("injection screenshot ok")
    browser.close()
