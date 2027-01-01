"""End-to-end Playwright browser verification for the 8 conversation/reliability checks."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"
FIXTURE_SCRIPT = Path(__file__).resolve().parent / "_fixture_server.py"
TOKEN = "tok_playwright_fixture"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urlopen(f"{url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError(f"Fixture server did not become ready at {url}")


def _record(results: list[dict[str, Any]], name: str, ok: bool, detail: str) -> None:
    results.append({"test": name, "passed": ok, "detail": detail})
    marker = "PASS" if ok else "FAIL"
    print(f"[{marker}] {name}: {detail}", flush=True)


def _send_chat(page: Any, text: str) -> None:
    composer = page.locator('form input[type="text"]')
    composer.wait_for(state="visible", timeout=10_000)
    composer.fill(text)
    page.locator('form button[type="submit"]').click()


def _wait_reply_contains(page: Any, needle: str, timeout: float = 15_000) -> str:
    page.get_by_text(needle, exact=False).first.wait_for(state="visible", timeout=timeout)
    return page.locator("div.overflow-y-auto").inner_text()


def main() -> int:
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["FIXTURE_PORT"] = str(port)
    env["PYTHONPATH"] = str(REPO_ROOT)

    proc = subprocess.Popen(
        [str(VENV_PYTHON), str(FIXTURE_SCRIPT)],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    results: list[dict[str, Any]] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    unauthorized_urls: list[str] = []
    try:
        try:
            _wait_ready(base_url)
        except RuntimeError:
            proc.terminate()
            out, err = proc.communicate(timeout=5)
            print(f"Fixture stdout:\n{out}\nFixture stderr:\n{err}", file=sys.stderr)
            raise
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 860})
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda resp: unauthorized_urls.append(resp.url) if resp.status == 401 else None,
            )

            # Cold unauthenticated load should check auth ONCE (not 12 private 401s).
            page.goto(base_url, wait_until="networkidle")
            cold_401_count = len(unauthorized_urls)
            _record(
                results,
                "0. Cold login single auth check",
                cold_401_count <= 1,
                f"unauthenticated_401_count={cold_401_count} (expected <= 1).",
            )
            page.locator("#access-token").fill(TOKEN)
            page.get_by_role("button", name="Sign in").click()
            page.locator('form input[type="text"]').wait_for(state="visible", timeout=10_000)

            # 1. "What should I do now? I have 45 minutes."
            _send_chat(page, "What should I do now? I have 45 minutes.")
            chat_text = _wait_reply_contains(page, "tightening your resume bullet points")
            save_btn = page.get_by_role("button", name="Save: Review resume bullet points")
            save_btn.wait_for(state="visible", timeout=10_000)
            _record(
                results,
                "1. What should I do now (45 min)",
                "tightening your resume bullet points" in chat_text and save_btn.is_visible(),
                "Replied with resume suggestion + Save chip; no unsolicited write.",
            )

            # 2. "Let's do the resume."
            _send_chat(page, "Let’s do the resume.")
            chat_text = _wait_reply_contains(page, "Continuing our resume plan")
            _record(
                results,
                "2. Follow-up continuity ('Let's do the resume')",
                "Continuing our resume plan" in chat_text,
                "Planner received prior exchange and continued the resume discussion.",
            )

            # 3. Save -> refresh -> save same suggestion again
            save_btn.click()
            page.get_by_role("button", name="Added: Review resume bullet points").wait_for(
                state="visible", timeout=10_000
            )
            page.reload(wait_until="networkidle")
            save_btn_after = page.get_by_role("button", name="Save: Review resume bullet points")
            save_btn_after.wait_for(state="visible", timeout=10_000)
            save_btn_after.click()
            replayed_btn = page.get_by_role("button", name="Already saved: Review resume bullet points")
            replayed_btn.wait_for(state="visible", timeout=10_000)
            replayed_label = replayed_btn.inner_text().strip()

            page.get_by_role("button", name="Tasks").click()
            task_matches = page.get_by_text("Review resume bullet points", exact=True).count()
            _record(
                results,
                "3. Save -> refresh -> save again",
                task_matches == 1 and replayed_label == "Already saved: Review resume bullet points",
                f"Tasks tab count={task_matches}; button label after replay='{replayed_label}'.",
            )
            page.get_by_role("button", name="Chat").click()
            page.locator('form input[type="text"]').wait_for(state="visible", timeout=10_000)

            # Remember original chat id from selector.
            selector = page.get_by_label("Chat conversation", exact=True)
            first_chat_id = selector.input_value()

            # 4. Start a slow reply, then switch chats mid-flight and send in the new chat.
            _send_chat(page, "Slow reply test")
            time.sleep(0.35)
            page.get_by_role("button", name="New", exact=True).click()
            time.sleep(0.15)
            composer = page.locator('form input[type="text"]')
            composer.fill("Fast message in second chat")
            switched_send_disabled = page.locator('form button[type="submit"]').is_disabled()
            page.locator('form button[type="submit"]').click()
            _wait_reply_contains(page, "Acknowledged (fixture).")
            time.sleep(2.6)
            new_chat_body = page.locator("div.overflow-y-auto").inner_text()
            leaked = "Delayed reply from the first chat." in new_chat_body

            # Return to original chat and confirm saved result is there.
            selector.select_option(first_chat_id)
            reopened = _wait_reply_contains(page, "Delayed reply from the first chat.")
            _record(
                results,
                "4. Switch chats mid-reply",
                (not leaked)
                and (not switched_send_disabled)
                and ("Delayed reply from the first chat." in reopened),
                f"leaked_to_new_chat={leaked}, send_disabled_while_other_finishes={switched_send_disabled}, reopened_has_reply=True.",
            )

            # 5. New chat opens empty, previous chat stays selectable.
            page.get_by_role("button", name="New", exact=True).click()
            empty_visible = page.get_by_text("Start a conversation").is_visible()
            option_count = selector.locator("option").count()
            _record(
                results,
                "5. New chat",
                empty_visible and option_count >= 2,
                f"empty_view={empty_visible}, dropdown_options={option_count} (includes 'New chat' + saved chat).",
            )

            # 6. Delete conversation removes chat, stays deleted after refresh, keeps task.
            options_before_delete = selector.locator("option").count()
            selector.select_option(first_chat_id)
            page.get_by_role("button", name="Delete conversation").wait_for(
                state="visible", timeout=10_000
            )
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="Delete conversation").click()
            page.get_by_text("Start a conversation").wait_for(state="visible", timeout=10_000)
            page.reload(wait_until="networkidle")
            remaining_options = page.get_by_label("Chat conversation", exact=True).locator("option").count()
            page.get_by_role("button", name="Tasks").click()
            tasks_after_delete = page.get_by_text("Review resume bullet points", exact=True).count()
            _record(
                results,
                "6. Delete conversation",
                remaining_options == options_before_delete - 1 and tasks_after_delete == 1,
                f"dropdown_options_before={options_before_delete}, after_reload={remaining_options}, tasks_remaining={tasks_after_delete}.",
            )
            page.get_by_role("button", name="Chat").click()
            page.locator('form input[type="text"]').wait_for(state="visible", timeout=10_000)

            # 7. Save chats off -> temporary chat not saved after refresh; earlier chats untouched.
            _send_chat(page, "Keep me saved before turning off")
            _wait_reply_contains(page, "Acknowledged (fixture).")
            saved_before = page.get_by_label("Chat conversation", exact=True).locator("option").count()
            page.get_by_label("Save chats").click()
            page.get_by_text("Temporary chat — not saved").wait_for(
                state="visible", timeout=10_000
            )
            _send_chat(page, "Temporary secret message")
            _wait_reply_contains(page, "Acknowledged (fixture).")
            page.reload(wait_until="networkidle")
            temp_still_active = page.get_by_text("Temporary chat — not saved").is_visible()
            temp_leaked = "Temporary secret message" in page.locator("div.overflow-y-auto").inner_text()
            page.get_by_label("Save chats").click()
            page.get_by_label("Chat conversation", exact=True).wait_for(state="visible", timeout=10_000)
            saved_after = page.get_by_label("Chat conversation", exact=True).locator("option").count()
            _record(
                results,
                "7. Save chats off (temporary mode)",
                temp_still_active and (not temp_leaked) and saved_after == saved_before,
                f"temp_mode_after_reload={temp_still_active}, temp_leaked={temp_leaked}, saved_options_before={saved_before}, saved_options_after_re_enable={saved_after}.",
            )

            # 8. "Help me plan January 5, 2027."
            _send_chat(page, "Help me plan January 5, 2027.")
            jan_text = _wait_reply_contains(page, "lookup date=2027-01-05")
            _record(
                results,
                "8. Specific date ('January 5, 2027')",
                "lookup date=2027-01-05" in jan_text,
                "Host context assembler passed date='2027-01-05' (not today).",
            )

            with urlopen(f"{base_url}/__fixture/observations", timeout=5.0) as resp:
                obs = json.loads(resp.read().decode("utf-8"))["observations"]
            print(f"\nModel observations recorded: {len(obs)}")
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    if console_errors or page_errors:
        print(f"Console errors: {console_errors}")
        print(f"Page errors: {page_errors}")
    failed = [r for r in results if not r["passed"]]
    print(f"\nSummary: {len(results) - len(failed)}/{len(results)} passed.")
    return 1 if (failed or page_errors) else 0


if __name__ == "__main__":
    raise SystemExit(main())
