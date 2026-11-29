"""Records the short demo shown at the top of the README.

    python scripts/demo_gif.py

Writes docs/images/demo.gif. Like guide_screenshots.py, the chat page is a stand-in served from
this machine, the browser uses its own temporary profile, and no AI service is contacted. The
numbers typed are made up (an invented phone number and a test card number). Needs Playwright's
Chromium and ffmpeg on the PATH.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from guide_screenshots import CHAT, EXTENSION_DIR, NOTICE, ROOT, STATE, Handler, wait_until

OUT = ROOT / "docs" / "images" / "demo.gif"
SIZE = {"width": 1000, "height": 560}
STEPS = (
    "Please call Ms. Kim back on 010-1234-5678 about the renewal.",
    "Refund for card 4111 1111 1111 1111, please.",
)


def record(p, port: int, video_dir: str) -> Path:
    STATE["page"] = (CHAT.replace("__TITLE__", "AI chat (demo page)").replace("__SEND__", "Send")
                     .replace("__Q__", "Can you tidy up this customer note for me?")
                     .replace("__A__", "Of course. Paste the note and tell me the tone you want."))
    with tempfile.TemporaryDirectory() as profile, tempfile.TemporaryDirectory() as tmp:
        extension = Path(tmp) / "extension"
        shutil.copytree(EXTENSION_DIR, extension)
        manifest_path = extension / "manifest.json"
        manifest = manifest_path.read_text(encoding="utf-8")
        # The demo domain is given at install, as the known AI sites are in the real package.
        manifest_path.write_text(manifest.replace('"host_permissions": [', '"host_permissions": ["*://*.test/*", ', 1),
                                 encoding="utf-8")
        context = p.chromium.launch_persistent_context(
            profile, channel="chromium", headless=True, locale="en-US", viewport=SIZE,
            record_video_dir=video_dir, record_video_size=SIZE,
            args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}",
                  "--lang=en", "--host-resolver-rules=MAP *.test 127.0.0.1"])
        try:
            sw = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
            settings = {"customServices": [{"name": "Demo chat", "domains": ["demo-ai.test"], "action": "allow"}]}
            sw.evaluate("s => chrome.storage.local.set({settings: s, inspectionNoticeAt: Date.now()})", settings)
            wait_until(lambda: "*://*.demo-ai.test/*" in sw.evaluate(
                "chrome.scripting.getRegisteredContentScripts().then(s => s[0] ? s[0].matches : [])"), message="page script")
            for blank in context.pages:
                blank.close()
            page = context.new_page()
            page.goto(f"http://chat.demo-ai.test:{port}/")
            page.wait_for_timeout(800)
            for text in STEPS:
                page.locator("#box").click()
                page.keyboard.type(text, delay=35)
                page.wait_for_timeout(400)
                page.keyboard.press("Enter")
                wait_until(lambda: page.evaluate(NOTICE), message="dialog")
                page.wait_for_timeout(2600)
                page.keyboard.press("Escape")
                wait_until(lambda: not page.evaluate(NOTICE), message="dialog closed")
                page.evaluate("document.getElementById('box').innerText = ''")
                page.wait_for_timeout(500)
            video = page.video
            page.close()
            return Path(video.path())
        finally:
            context.close()


def main() -> int:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is needed on the PATH")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p, tempfile.TemporaryDirectory() as video_dir:
            video = record(p, server.server_address[1], video_dir)
            graph = "fps=10,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.6", "-i", str(video),
                            "-vf", graph, "-loop", "0", str(OUT)], check=True)
    finally:
        server.shutdown()
    print(OUT.relative_to(ROOT), f"{OUT.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
