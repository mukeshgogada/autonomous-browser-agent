"""Playwright browser automation primitives used by the agent."""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any

if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright


class BrowserController:
    """Thin wrapper around Playwright with resilient browser actions."""

    def __init__(self, screenshot_dir: Path, headless: bool, timeout_ms: int) -> None:
        self.screenshot_dir = screenshot_dir
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    def __enter__(self) -> "BrowserController":
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def start(self) -> None:
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        self.browser = self._playwright.chromium.launch(headless=self.headless)
        self.context = self.browser.new_context(
            viewport={"width": 1440, "height": 1000},
            ignore_https_errors=True,
        )
        self.context.set_default_timeout(self.timeout_ms)
        self.page = self.context.new_page()

    def close(self) -> None:
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self._playwright:
            self._playwright.stop()

    def ensure_page(self) -> Page:
        if not self.page:
            raise RuntimeError("Browser page is not initialized")
        return self.page

    def capture_screenshot(self, execution_id: int, step_number: int) -> str:
        page = self.ensure_page()
        path = self.screenshot_dir / f"execution_{execution_id}_step_{step_number}.png"
        page.screenshot(path=str(path), full_page=True)
        return str(path)

    def get_state(self) -> dict[str, Any]:
        page = self.ensure_page()
        text = self.extract_text(max_chars=6000)
        return {
            "url": page.url,
            "title": page.title(),
            "text": text,
            "interactive_elements": self.describe_interactive_elements(),
        }

    def describe_interactive_elements(self, limit: int = 80) -> list[dict[str, str]]:
        page = self.ensure_page()
        elements = page.locator(
            "a, button, input, textarea, select, [role=button], [role=link], [contenteditable=true]"
        )
        descriptions: list[dict[str, str]] = []
        count = min(elements.count(), limit)
        for index in range(count):
            element = elements.nth(index)
            try:
                if not element.is_visible():
                    continue
                text = (element.inner_text(timeout=500) or "").strip()
                aria = element.get_attribute("aria-label") or ""
                placeholder = element.get_attribute("placeholder") or ""
                name = " ".join(part for part in [text, aria, placeholder] if part).strip()
                tag = element.evaluate("el => el.tagName.toLowerCase()")
                selector = self._selector_for(tag, name, index)
                descriptions.append(
                    {
                        "index": str(index),
                        "tag": tag,
                        "name": name[:120],
                        "selector_hint": selector,
                    }
                )
            except Exception:
                continue
        return descriptions

    def execute_action(self, action: dict[str, Any]) -> str:
        action_type = action.get("type")
        page = self.ensure_page()

        if action_type == "navigate":
            url = action["url"]
            page.goto(url, wait_until="domcontentloaded")
            try:
                page.wait_for_load_state("networkidle", timeout=min(self.timeout_ms, 15000))
            except Exception:
                pass
            return f"Navigated to {url}"

        if action_type == "click":
            locator = self._resolve_locator(action)
            locator.click()
            self._wait_softly()
            return f"Clicked {action.get('target') or action.get('selector')}"

        if action_type == "fill":
            locator = self._resolve_locator(action)
            locator.fill(action.get("text", ""))
            self._wait_softly()
            return f"Filled {action.get('target') or action.get('selector')}"

        if action_type == "press":
            key = action.get("key", "Enter")
            if action.get("selector") or action.get("target"):
                self._resolve_locator(action).press(key)
            else:
                page.keyboard.press(key)
            self._wait_softly()
            return f"Pressed {key}"

        if action_type == "extract_text":
            return self.extract_text(max_chars=int(action.get("max_chars", 12000)))

        if action_type == "extract_tables":
            return self.extract_tables()

        if action_type == "wait":
            page.wait_for_timeout(int(action.get("milliseconds", 1500)))
            return "Waited for page updates"

        if action_type == "done":
            return action.get("result", "Task completed")

        raise ValueError(f"Unsupported action type: {action_type}")

    def extract_text(self, max_chars: int = 12000) -> str:
        page = self.ensure_page()
        try:
            text = page.locator("body").inner_text(timeout=self.timeout_ms)
        except Exception:
            text = ""
        normalized = re.sub(r"\n{3,}", "\n\n", text).strip()
        return normalized[:max_chars]

    def extract_tables(self) -> str:
        page = self.ensure_page()
        tables = page.locator("table")
        extracted: list[str] = []
        for table_index in range(tables.count()):
            rows = tables.nth(table_index).locator("tr")
            extracted.append(f"Table {table_index + 1}")
            for row_index in range(rows.count()):
                cells = rows.nth(row_index).locator("th, td")
                values = [cells.nth(i).inner_text().strip() for i in range(cells.count())]
                extracted.append(" | ".join(values))
        return "\n".join(extracted) if extracted else "No tables found on page."

    def _resolve_locator(self, action: dict[str, Any]):
        page = self.ensure_page()
        selector = action.get("selector")
        target = action.get("target")
        if selector:
            return page.locator(selector).first()
        if target:
            candidates = [
                page.get_by_placeholder(target, exact=False),
                page.get_by_label(target, exact=False),
                page.get_by_text(target, exact=False),
                page.get_by_role("button", name=re.compile(re.escape(target), re.I)),
                page.get_by_role("link", name=re.compile(re.escape(target), re.I)),
            ]
            for candidate in candidates:
                try:
                    if candidate.count() > 0:
                        return candidate.first()
                except Exception:
                    continue
        raise ValueError("Action requires 'selector' or 'target'")

    def _wait_softly(self) -> None:
        page = self.ensure_page()
        page.wait_for_timeout(800)
        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass

    @staticmethod
    def _selector_for(tag: str, name: str, index: int) -> str:
        if name:
            escaped = name.replace('"', '\\"')[:80]
            return f'{tag}:has-text("{escaped}")'
        return f"{tag} >> nth={index}"
