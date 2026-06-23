"""LLM-driven autonomous browser agent."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Any

from browser_controller import BrowserController
from config import Settings
from memory import MemoryStore


SYSTEM_PROMPT = """
You are an autonomous browser agent. Turn the user task and current browser
state into exactly one next browser action.

Return strict JSON only, with this shape:
{
  "thought": "brief private reasoning for the operator",
  "action": {
    "type": "navigate|click|fill|press|extract_text|extract_tables|wait|done",
    "...": "action-specific fields"
  }
}

Action fields:
- navigate: {"type":"navigate","url":"https://example.com"}
- click: {"type":"click","selector":"css selector"} or {"type":"click","target":"visible text"}
- fill: {"type":"fill","selector":"css selector","text":"value"} or {"type":"fill","target":"label/placeholder","text":"value"}
- press: {"type":"press","key":"Enter","selector":"optional css selector"}
- extract_text: {"type":"extract_text","max_chars":12000}
- extract_tables: {"type":"extract_tables"}
- wait: {"type":"wait","milliseconds":1500}
- done: {"type":"done","result":"final answer with useful details and sources"}

Prefer public websites, avoid login flows, and stop with done when the task has
enough evidence. If a selector is uncertain, use target text from the visible
interactive elements. Keep results concise but include URLs, names, prices, or
other collected facts when relevant.
""".strip()


@dataclass
class AgentEvent:
    """UI-friendly event emitted during an execution."""

    kind: str
    message: str
    data: dict[str, Any]


class AutonomousBrowserAgent:
    """Coordinates LLM planning, Playwright execution, and SQLite persistence."""

    def __init__(self, settings: Settings, memory: MemoryStore) -> None:
        self.settings = settings
        self.memory = memory
        self.provider, self.model = self._resolve_provider_model()

    def run(self, task: str) -> Generator[AgentEvent, None, dict[str, Any]]:
        execution_id = self.memory.create_execution(task, self.provider, self.model)
        self.memory.add_prompt(execution_id, "system", SYSTEM_PROMPT)
        self.memory.add_prompt(execution_id, "user", task)
        self.memory.add_log(execution_id, "info", "Execution started")

        yield AgentEvent("start", "Execution started", {"execution_id": execution_id})

        messages: list[dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": task},
        ]

        final_result = ""
        try:
            with BrowserController(
                screenshot_dir=self.settings.screenshot_dir,
                headless=self.settings.browser_headless,
                timeout_ms=self.settings.browser_timeout_ms,
            ) as browser:
                for step_number in range(1, self.settings.max_steps + 1):
                    page_state = browser.get_state()
                    messages.append(
                        {
                            "role": "user",
                            "content": self._state_prompt(task, page_state, step_number),
                        }
                    )

                    decision = self._call_llm_with_retries(messages, execution_id)
                    thought = decision.get("thought", "")
                    action = decision.get("action", {"type": "done", "result": "No action returned."})
                    action_type = action.get("type", "unknown")

                    yield AgentEvent(
                        "reasoning",
                        thought or f"Step {step_number}: {action_type}",
                        {
                            "execution_id": execution_id,
                            "step_number": step_number,
                            "action": action,
                        },
                    )

                    observation = browser.execute_action(action)
                    screenshot_path = None
                    if action_type != "done":
                        screenshot_path = browser.capture_screenshot(execution_id, step_number)

                    self.memory.add_action(
                        execution_id=execution_id,
                        step_number=step_number,
                        thought=thought,
                        action_type=action_type,
                        action_payload=action,
                        observation=observation,
                        screenshot_path=screenshot_path,
                    )
                    self.memory.add_log(execution_id, "info", f"Step {step_number}: {action_type}")

                    yield AgentEvent(
                        "step",
                        observation,
                        {
                            "execution_id": execution_id,
                            "step_number": step_number,
                            "thought": thought,
                            "action": action,
                            "observation": observation,
                            "screenshot_path": screenshot_path,
                        },
                    )

                    messages.append(
                        {
                            "role": "assistant",
                            "content": json.dumps(decision, ensure_ascii=False),
                        }
                    )
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Observation from step {step_number}: {observation[:4000]}",
                        }
                    )

                    if action_type == "done":
                        final_result = action.get("result", observation)
                        self.memory.finish_execution(execution_id, "completed", result=final_result)
                        self.memory.add_log(execution_id, "info", "Execution completed")
                        yield AgentEvent(
                            "done",
                            final_result,
                            {"execution_id": execution_id, "result": final_result},
                        )
                        return {"execution_id": execution_id, "result": final_result}

                final_result = "Reached the configured step limit before completion."
                self.memory.finish_execution(execution_id, "step_limit", result=final_result)
                yield AgentEvent("done", final_result, {"execution_id": execution_id, "result": final_result})
                return {"execution_id": execution_id, "result": final_result}

        except Exception as exc:
            error = str(exc) or repr(exc)
            self.memory.add_log(execution_id, "error", error)
            self.memory.finish_execution(execution_id, "failed", error=error)
            yield AgentEvent("error", error, {"execution_id": execution_id, "error": error})
            return {"execution_id": execution_id, "error": error}

    def _call_llm_with_retries(self, messages: list[dict[str, str]], execution_id: int) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(1, self.settings.retry_attempts + 2):
            try:
                response = self._call_llm(messages)
                return self._parse_json_response(response)
            except Exception as exc:
                last_error = exc
                self.memory.add_log(execution_id, "warning", f"LLM attempt {attempt} failed: {exc}")
                time.sleep(min(2 * attempt, 5))
        raise RuntimeError(f"LLM failed after retries: {last_error}")

    def _call_llm(self, messages: list[dict[str, str]]) -> str:
        if self.provider == "openai":
            return self._call_openai(messages)
        if self.provider == "gemini":
            return self._call_gemini(messages)
        raise ValueError(f"Unsupported LLM provider: {self.provider}")

    def _call_openai(self, messages: list[dict[str, str]]) -> str:
        if not self.settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")

        from openai import OpenAI

        client = OpenAI(api_key=self.settings.openai_api_key)
        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        return response.choices[0].message.content or "{}"

    def _call_gemini(self, messages: list[dict[str, str]]) -> str:
        if not self.settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")

        import google.generativeai as genai

        genai.configure(api_key=self.settings.gemini_api_key)
        model = genai.GenerativeModel(self.model)
        prompt = "\n\n".join(f"{msg['role'].upper()}:\n{msg['content']}" for msg in messages)
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.2, "response_mime_type": "application/json"},
        )
        return response.text or "{}"

    def _parse_json_response(self, raw_response: str) -> dict[str, Any]:
        cleaned = raw_response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            cleaned = cleaned.replace("json\n", "", 1)
        parsed = json.loads(cleaned)
        if "action" not in parsed:
            raise ValueError("LLM response missing action")
        return parsed

    def _resolve_provider_model(self) -> tuple[str, str]:
        provider = self.settings.llm_provider
        if provider == "gemini":
            return provider, self.settings.gemini_model
        return "openai", self.settings.openai_model

    @staticmethod
    def _state_prompt(task: str, page_state: dict[str, Any], step_number: int) -> str:
        return json.dumps(
            {
                "task": task,
                "step_number": step_number,
                "current_url": page_state["url"],
                "page_title": page_state["title"],
                "visible_text": page_state["text"],
                "interactive_elements": page_state["interactive_elements"],
                "instruction": "Choose the single best next action. Return strict JSON only.",
            },
            ensure_ascii=False,
        )
