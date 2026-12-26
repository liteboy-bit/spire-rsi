import httpx
import pytest

from spire_rsi.explain import streaming_eval as s


def pair(i=0):
    jobs = []
    for arm in s.arms("B3", i):
        body = s.payload(arm, "同一底稿", "知识")
        jobs.append(dict(task="B3", arm=arm, body=body, hash=s.digest(body), index=i, screen="a"))
    return jobs


def test_interleaved_and_byte_equality():
    assert [s.arms("B3", i)[0] for i in range(4)] == list(s.ARMS)
    for i in range(6):
        jobs = pair(i)
        s.check_pair(jobs)
        jobs[2]["body"]["messages"][1]["content"] += " "
        jobs[2]["hash"] = s.digest(jobs[2]["body"])
        with pytest.raises(ValueError, match="wire_changed"):
            s.check_pair(jobs)


def stream(finish="stop", model=s.MODEL, usage=True, status=200):
    chunks = [
        dict(model=model, choices=[dict(delta=dict(reasoning_content="hidden"))]),
        dict(choices=[dict(delta=dict(content="正在分析……"))]),
        dict(choices=[dict(delta=dict(content="休息以保住下一战血线。"), finish_reason=finish)]),
    ]
    if usage:
        chunks.append(dict(usage=dict(prompt_tokens=15, completion_tokens=4, total_tokens=19)))
    txt = "".join("data: " + s.bench.compact(x) + "\n\n" for x in chunks) + "data: [DONE]\n\n"

    def handler(request):
        return httpx.Response(status, text=txt)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return s.attempt(client, pair()[0]["body"], iter([0, 2, 4]).__next__)


def test_ttft_and_all_costs():
    assert not s.visible("## 固定开头和渠道信息\n正在分析……")
    ok = stream()
    assert "hidden" not in str(ok) and ok["ttft"] == 2 and ok["seconds"] == 4
    trunc = stream("length")
    assert trunc["status"] == "truncated"
    failed = {**ok, "status": "failed", "ttft": None, "seconds": 10}
    stats = s.timings([ok, trunc, failed, {**ok, "kind": "repair"}])
    assert stats["tokens"] == 76 and stats["wall"] == 22 and stats["within_3s"] == 0.75
    assert stats["full_p95"] == 10


def test_halts():
    assert stream(usage=False)["fatal"] == "missing_or_invalid_usage"
    assert stream(model="unexpected")["fatal"] == "unplanned_model"
    assert stream(status=401)["fatal"] == "auth"
    body = pair()[0]["body"]
    for used, calls in ((119999, 1), (0, 24)):
        with pytest.raises(ValueError, match="budget_stop"):
            s.reserve(body, used, calls)
    with pytest.raises(ValueError, match="wrong_plan"):
        s.validate_plan({}, "tampered")


def test_sidebar_json_does_not_count_as_visible():
    raw = {**stream(), "text": '{"recommendation":"候选"}'}
    reviewed = s.sidebar_timings([raw, stream("length")])
    assert raw["ttft"] == 2
    assert reviewed["visible_n"] == 1 and reviewed["within_3s"] == 0.5
    assert reviewed["tokens"] == 38 and reviewed["wall"] == 8
    assert reviewed["completed_markdown"]["attempts"] == 0
