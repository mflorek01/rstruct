"""Frozen single-call retrieval-and-synthesis agent for scored comparisons.

The harness launches this file in one isolated condition directory.  The script
uses only that condition's adapter, sends the retrieved packet to the pinned
model snapshot, and emits the common answer schema.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from rstruct.experiment.representations import Retriever


MODEL = "gpt-5.4-mini-2026-03-17"
ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["schema", "answer", "source_anchors", "claims", "proposed_experiments", "confidence"],
    "properties": {
        "schema": {"type": "string", "const": "rstruct-benchmark-answer/v1"},
        "answer": {"type": "string"},
        "source_anchors": {"type": "array", "items": {"type": "string"}},
        "claims": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["text", "source_anchors"],
                "properties": {"text": {"type": "string"}, "source_anchors": {"type": "array", "items": {"type": "string"}}},
            },
        },
        "proposed_experiments": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    },
}


def response_text(payload: dict) -> str:
    for output in payload.get("output", []):
        for content in output.get("content", []):
            if content.get("type") == "output_text":
                return content["text"]
    raise RuntimeError("Responses API returned no output_text")


def call_openai(prompt: str) -> tuple[dict, dict]:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is unavailable")
    body = {
        "model": MODEL,
        "reasoning": {"effort": "low"},
        "max_output_tokens": 2200,
        "input": [
            {"role": "system", "content": [{"type": "input_text", "text": "You are a careful research-continuity evaluator. Use only the supplied condition packet. Distinguish exploratory from held-out evidence, preserve scope and negative results, never invent facts, and cite only supplied PRIMARY_ANCHOR values. Return concise JSON matching the schema."}]},
            {"role": "user", "content": [{"type": "input_text", "text": prompt}]},
        ],
        "text": {"format": {"type": "json_schema", "name": "rstruct_benchmark_answer", "strict": True, "schema": ANSWER_SCHEMA}},
    }
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(body).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    last_error: Exception | None = None
    for attempt in range(6):
        try:
            with urlopen(request, timeout=180) as response:
                payload = json.loads(response.read())
            return json.loads(response_text(payload)), payload.get("usage", {})
        except HTTPError as error:
            last_error = error
            if error.code not in {408, 409, 429, 500, 502, 503, 504}:
                detail = error.read().decode(errors="replace")
                raise RuntimeError(f"OpenAI API {error.code}: {detail[:2000]}") from error
            time.sleep(min(2 ** attempt, 30))
    raise RuntimeError(f"OpenAI API retries exhausted: {last_error}")


def main() -> int:
    payload = json.loads(sys.stdin.read())
    condition = payload["condition"]
    condition_root = Path(payload["condition_root"]).resolve()
    if Path.cwd().resolve() != condition_root:
        raise RuntimeError("agent working directory is not the isolated condition root")
    repository = condition_root.parents[1]
    task = payload["task"]
    retriever = Retriever(repository, condition)
    result = retriever.search(task["question"], task.get("retrieval_limit", 8), task_kind=task.get("kind"), domain=task.get("domain"))
    packet = []
    for index, hit in enumerate(result["hits"], 1):
        packet.append(f"DOCUMENT {index}\nPRIMARY_ANCHOR: {hit['primary_anchor']}\nPATH: {hit['path']}\nCONTENT:\n{hit['snippet']}")
    prompt = (
        f"TASK ID: {task['id']}\nTASK TYPE: {task['kind']}\nQUESTION: {task['question']}\n\n"
        "Answer from the retrieved material only. The top-level source_anchors must contain the minimal set of PRIMARY_ANCHOR values supporting the answer. Every substantive claim needs its own anchors. If evidence is absent, say so.\n\n"
        + "\n\n".join(packet)
    )
    answer, usage = call_openai(prompt)
    answer["_metrics"] = {
        "model": MODEL,
        "retrieved_bytes": result["retrieved_bytes"],
        "estimated_retrieved_tokens": result["estimated_tokens"],
        "retrieval_tool_calls": result["tool_calls"],
        "retrieval_elapsed_ns": result["elapsed_ns"],
        "api_usage": usage,
    }
    sys.stdout.write(json.dumps(answer))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

