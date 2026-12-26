"""Explicit, metered gateway execution for a frozen EX plan (never invoked by preflight)."""

from __future__ import annotations

import json
import math
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from time import perf_counter

import httpx

from ..llm.client import OpenAIChatClient
from .real_study import digest, gateway_endpoint, materialize, parse_answer, verify_plan, wire_bytes


def _d(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid_amount")
    return Decimal(str(value))


def _admit(plan, approval, config, out):
    verify_plan(plan)
    if not isinstance(approval, dict) or any(
        approval.get(k) is not True for k in ("approved", "authorize_public_transfer")
    ):
        raise ValueError("explicit_budget_and_transfer_approval_required")
    unpriced = approval.get("currency") == "UNPRICED"
    if not unpriced and any(
        approval.get(k) is not True for k in ("prices_verified", "input_bound_verified")
    ):
        raise ValueError("explicit_priced_budget_approval_required")
    if approval.get("plan_digest") != plan["plan_digest"]:
        raise ValueError("approval_plan_mismatch")
    if not approval.get("output_dir") or Path(approval["output_dir"]).resolve() != out.resolve():
        raise ValueError("approval_output_mismatch")
    try:
        end = datetime.fromisoformat(approval["expires_at"].replace("Z", "+00:00"))
        if end.tzinfo is None or end <= datetime.now(UTC):
            raise ValueError("approval_expired")
    except (TypeError, AttributeError, KeyError):
        raise ValueError("approval_expiry_required") from None
    endpoint = gateway_endpoint(config.base_url)
    spec = plan["provider"]
    if (
        approval.get("endpoint") != endpoint
        or spec.get("endpoint") != endpoint
        or config.model != spec["model"]
        or config.reasoning_effort != spec["reasoning_effort"]
        or config.temperature != spec["temperature"]
        or config.max_tokens != spec["max_tokens"]
        or config.timeout_seconds != spec["timeout_seconds"]
    ):
        raise ValueError("gateway_or_model_mismatch")
    if approval.get("expected_response_model") != spec["expected_response_model"]:
        raise ValueError("approval_response_model_mismatch")
    from .history_groups import audit_wire

    if any(
        r.get("body_digest") != digest(r["body"])
        or audit_wire(r["body"]["messages"])["status"] != "pass"
        for r in plan["requests"]
    ):
        raise ValueError("frozen_wire_mismatch_or_privacy_failure")
    if not all(check["audit"]["status"] == "pass" for check in plan["arm_diffs"]):
        raise ValueError("arm_wire_difference_not_verified")
    if any(case.get("knowledge_status") != "ready_public_conditions" for case in plan["cases"]):
        raise ValueError("condition_evidence_not_ready")
    if any(
        type(approval.get(k)) is not int or approval[k] < 1
        for k in ("max_requests", "max_total_tokens")
    ):
        raise ValueError("invalid_hard_budget")
    curr = approval.get("currency")
    if not isinstance(curr, str) or not curr.strip():
        raise ValueError("price_currency_required")
    if unpriced:
        if approval["max_requests"] > 32 or approval["max_total_tokens"] > 150_000:
            raise ValueError("unpriced_hard_cap_exceeds_pilot")
        if any(approval.get(k) is not None for k in (
            "input_per_million", "output_per_million", "max_cost",
        )) or any(plan["budget"].get(k) is not None for k in (
            "input_per_million", "output_per_million",
        )) or plan["budget"].get("currency") not in (None, "UNPRICED"):
            raise ValueError("unpriced_tariff_conflict")
        return endpoint, None, None, None
    pi, po, ceiling = (
        _d(approval.get(k))
        for k in (
            "input_per_million",
            "output_per_million",
            "max_cost",
        )
    )
    if pi <= 0 or po <= 0 or ceiling <= 0:
        raise ValueError("positive_verified_tariff_and_budget_required")
    for k in ("input_per_million", "output_per_million", "currency"):
        if plan["budget"][k] is not None and plan["budget"][k] != approval[k]:
            raise ValueError("approved_price_differs_from_preflight")
    # Require the whole pilot to fit, including the registered retry allowance.
    bound_cost = (
        plan["budget"]["max_input_envelope"] * pi + plan["budget"]["max_output_cap"] * po
    ) / 1_000_000
    if (
        approval["max_requests"] < plan["budget"]["max_requests"]
        or (approval["max_total_tokens"] < plan["budget"]["total_token_envelope"])
        or ceiling < bound_cost
    ):
        raise ValueError("approved_budget_below_plan_envelope")
    return endpoint, pi, po, ceiling


class _InspectTransport(httpx.BaseTransport):
    """Use the existing client's JSON/auth/timeout assembly; audit the exact request.

    Keep visible text, reported model and strict provider usage only. Do not forward
    authorization, credentials, extra reasoning fields or raw provider error bodies to the ledger.
    """

    def __init__(self, body, endpoint, injected=None):
        self.body, self.endpoint, self.injected = body, endpoint, injected
        self.called = False
        self.model = self.finish = self.visible = self.usage = None
        self.code = None

    def handle_request(self, request):
        if str(request.url) != self.endpoint or request.method != "POST":
            raise ValueError("wrong_wire_destination")
        if request.content != wire_bytes(self.body):
            raise ValueError("wire_bytes_mismatch")
        self.called = True
        if self.injected is None:
            # Uses the usual httpx environment/proxy selection, no redirect or automatic retry.
            with httpx.Client(follow_redirects=False) as client:
                response = client.send(request)
                raw = self._read_response(response)
        else:
            response = self.injected.handle_request(request)
            try:
                raw = self._read_response(response)
            finally:
                response.close()
        return httpx.Response(self.code, json=raw, request=request)

    def _read_response(self, response):
        self.code = response.status_code
        if not 200 <= self.code < 300:
            return {}
        response.read()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("malformed_gateway_response")
        choices = data.get("choices")
        first = choices[0] if isinstance(choices, list) and len(choices) == 1 else {}
        message = first.get("message") if isinstance(first, dict) else {}
        self.finish = first.get("finish_reason") if isinstance(first, dict) else None
        self.model = data.get("model") if isinstance(data.get("model"), str) else None
        visible = message.get("content") if isinstance(message, dict) else None
        if isinstance(visible, str) and not any(
            term in visible.casefold() for term in ("<think", "</think", '"reasoning_content"')
        ):
            self.visible = visible
        usage = data.get("usage")
        names = ("prompt_tokens", "completion_tokens", "total_tokens")
        if isinstance(usage, dict) and all(
            type(usage.get(k)) is int and usage[k] >= 0 for k in names
        ):
            p, c, total = (usage[k] for k in names)
            details = usage.get("completion_tokens_details") or {}
            reason = details.get("reasoning_tokens") if isinstance(details, dict) else None
            if (
                p > 0
                and total == p + c
                and (reason is None or type(reason) is int and 0 <= reason <= c)
            ):
                self.usage = {k: usage[k] for k in names}
                self.usage["reasoning_tokens"] = reason  # already included in completion
        # The legacy client supplies compatibility defaults; never rely on those
        # for signed accounting or model identity. Use the independently checked fields above.
        return {
            "model": self.model,
            "choices": [{"message": {"content": self.visible or ""}, "finish_reason": self.finish}],
            "usage": self.usage or {},
        }


def _append(path, record):
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        f.flush()


def execute(plan, approval, config, output_dir, *, transport=None):
    """One caller-approved run. Without affirmative scope/caps, even the client is not built.

    The caller must obtain the user's actual budget approval for the specified plan, destination,
    rates and upper bound; possession of a config or model key is not approval.
    An injected MockTransport test is never labeled as a real call or a real answer.
    """
    out = Path(output_dir)
    endpoint, pi, po, ceiling = _admit(plan, approval, config, out)
    if transport is None and not os.environ.get(config.api_key_env):
        raise ValueError("gateway_credential_missing_before_send")
    out.mkdir(parents=True, exist_ok=False)
    for sub in ("restricted", "metrics", "reports"):
        (out / sub).mkdir()
    spec = plan["provider"]
    used = calls = 0
    spend = Decimal(0)
    costs_known = ceiling is not None
    usage_complete = True
    prompt = completion = reasoning = reasoning_missing = 0
    failed, skipped, elapsed = {}, {}, []
    stop = None
    answers = {}
    source = "mock_transport" if transport is not None else "real_provider"
    ledger = out / "restricted/attempts.jsonl"
    for row in plan["requests"]:
        if stop:
            break
        request_id = row["request_id"]
        if row.get("depends_on") and row["depends_on"] not in answers:
            skipped[request_id] = "missing_valid_quick_answer"
            continue
        try:
            body = materialize(row, answers.get(row.get("depends_on")))
        except ValueError as exc:
            if str(exc) == "history_exceeds_reviewed_bound":
                skipped[request_id] = "history_exceeds_reviewed_bound"
                continue
            stop = str(exc)
            break
        reserved_in, reserved_out = len(wire_bytes(body)) + 256, row["output_cap"]
        reserved_cost = None if ceiling is None else (
            reserved_in * pi + reserved_out * po
        ) / 1_000_000
        for attempt in range(spec["max_retries"] + 1):
            if (
                calls >= min(approval["max_requests"], plan["budget"]["max_requests"])
                or used + reserved_in + reserved_out
                > min(approval["max_total_tokens"], plan["budget"]["total_token_envelope"])
                or (ceiling is not None and spend + reserved_cost > ceiling)
            ):
                stop = "budget_exhausted_before_send"
                break
            wire = _InspectTransport(body, endpoint, transport)
            try:
                client = OpenAIChatClient(
                    config, api_key="mock-only" if transport is not None else None, transport=wire
                )
            except Exception:
                stop = "gateway_client_unavailable_before_send"
                break
            record = {
                "request_id": row["request_id"],
                "attempt": attempt + 1,
                "source": source,
                "body": body,
                "wire_digest": digest(body),
            }
            _append(out / "restricted/dispatches.jsonl", record)
            started = perf_counter()
            err = None
            try:
                client.chat(
                    body["messages"],
                    temperature=body["temperature"],
                    reasoning_effort=body.get("reasoning_effort"),
                    max_tokens=body["max_tokens"],
                    timeout_seconds=spec["timeout_seconds"],
                )
            except Exception:
                err = "gateway_error"  # never record raw error, credential, or reasoning
            calls += int(wire.called)
            usage = wire.usage
            actual = None
            if usage is None:
                usage_complete = not wire.called
                costs_known = costs_known and usage_complete
                stop = "usage_unknown_stop" if wire.called else "dispatch_rejected"
                if wire.code in (402, 429):
                    stop = "gateway_quota_or_throttle_usage_unknown"
            else:
                used += usage["total_tokens"]
                prompt += usage["prompt_tokens"]
                completion += usage["completion_tokens"]
                if usage["reasoning_tokens"] is None:
                    reasoning_missing += 1
                else:
                    reasoning += usage["reasoning_tokens"]
                if ceiling is not None:
                    actual = (
                        usage["prompt_tokens"] * pi + usage["completion_tokens"] * po
                    ) / 1_000_000
                    spend += actual
                if (
                    usage["prompt_tokens"] > reserved_in
                    or usage["completion_tokens"] > reserved_out
                ):
                    stop = "provider_exceeded_approved_envelope"
            if not stop and wire.model != spec["expected_response_model"]:
                stop = "model_version_mismatch"
            if not stop and (err or wire.visible is None):
                stop = err or "visible_text_unavailable"
            result = None
            if not stop:
                if wire.finish != "stop":
                    err = "truncated_or_unfinished"
                else:
                    try:
                        result = parse_answer(wire.visible, row)
                    except (ValueError, TypeError, KeyError):
                        err = "invalid_visible_reply"
            if result is not None:
                result.update(
                    request_id=row["request_id"],
                    arm=row["arm"],
                    mode=row["mode"],
                    question_code=row["question_code"],
                    response_source=source,
                )
                answers[row["request_id"]] = result
                _append(out / "reports/answers.jsonl", result)
            record.update(
                status="pass" if result is not None else "fail",
                error=stop or err,
                model_seen=wire.model,
                finish_reason=wire.finish,
                usage=usage,
                cost=float(actual) if actual is not None else None,
                elapsed_seconds=perf_counter() - started,
                http_status=wire.code,
                raw_visible_response=wire.visible,
                dispatched=wire.called,
            )
            _append(ledger, record)
            if wire.called:
                elapsed.append(record["elapsed_seconds"])
            if result is not None or stop:
                break
            if attempt == spec["max_retries"]:
                failed[request_id] = err or "attempts_exhausted"
    turns = [
        {"request_id": r["request_id"],
         "status": "pass" if r["request_id"] in answers else
         "fail" if r["request_id"] in failed else
         "skipped" if r["request_id"] in skipped else "not_completed",
         "reason": failed.get(r["request_id"]) or skipped.get(r["request_id"]) or
         (None if r["request_id"] in answers else stop)}
        for r in plan["requests"]
    ]
    (out / "reports/turns.json").write_text(
        json.dumps(turns, ensure_ascii=False, indent=2), encoding="utf8"
    )
    elapsed.sort()
    summary = {
        "schema": "ex.real_study_result/1",
        "plan_digest": plan["plan_digest"],
        "source": source,
        "status": "blocked" if stop else "partial" if failed or skipped else "complete",
        "stop_reason": stop,
        "logical_turns": plan["budget"]["logical_turns"],
        "completed_turns": len(answers),
        "attempts": calls,
        "failed_turns": len(failed),
        "skipped_turns": len(skipped),
        "known_tokens": used,
        "usage_complete": usage_complete,
        "tokens_prompt": prompt,
        "tokens_completion": completion,
        "tokens_reasoning": reasoning if not reasoning_missing else None,
        "reasoning_known_subtotal": reasoning,
        "reasoning_usage_missing": reasoning_missing,
        "latency_p50_seconds": elapsed[math.ceil(len(elapsed) * 0.50) - 1] if elapsed else None,
        "latency_p95_seconds": elapsed[math.ceil(len(elapsed) * 0.95) - 1] if elapsed else None,
        "latency_measure": "synchronous attempted request wall seconds; nearest rank",
        "known_cost": float(spend) if ceiling is not None else None,
        "total_cost_known": costs_known,
        "currency": approval["currency"],
        "real_requests": calls if transport is None else 0,
        "real_answers": len(answers) if transport is None else 0,
        "quality": "not_evaluated",
    }
    (out / "metrics/summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return summary
