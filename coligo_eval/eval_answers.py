"""End-to-end answer evaluation against the running Coligo API (POST /chat).

Merged from the original coligo_eval kit. Kept from the kit: deterministic
scoring (common.score_reply), a fresh session per question and repeat, and
raw replies saved for every row. Added:
  * every request sends "debug": true; the row stores the server trace
    (path, model_used, llm_calls, llm_tokens, tools, chunk indexes, verifier,
    per-stage timings, error) summed over all turns of the item;
  * per-type swap columns (community / year / branch / metric = mark<->rank),
    refusal, blank-cell honesty and the unsupported-number count;
  * resumable: rows are appended, and (label, id, repeat) already in the CSV
    are skipped;
  * rate limiting: paced to --tpm tokens/minute; HTTP 429 or a provider
    rate-limit error backs off and retries the item with a NEW session (the
    attempt count is recorded); a daily-quota error stops the run cleanly.

The kit's direct-Gemini zero-shot mode was removed: the zero-shot baseline
is now PIPELINE=zeroshot inside the app, so it uses exactly the same model,
temperature and persona as the other configurations.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from coligo_eval.common import (
    extract_numbers,
    load_questions,
    normalize_text,  # noqa: E402
    score_reply,
)

# Same constants the app's numeric verifier allows (api/services/numeric_verifier.py).
ALLOWED_CONSTANTS = [200, 100, 50, 2, 4, 24, 1, 2023, 2024, 2025, 2026]
RATE_LIMIT_MARKERS = (
    "429",
    "rate limit",
    "rate_limit",
    "resource_exhausted",
    "too many requests",
    # Provider capacity errors (e.g. NVIDIA NIM queue full): also not an answer.
    "503",
    "overloaded",
)
DAILY_QUOTA_MARKERS = ("per day", "perday", "tpd", "rpd", "daily")
BACKOFF_SECONDS = [30, 60, 120, 240]

FIELDS = [
    "label",
    "id",
    "stratum",
    "repeat",
    "n_turns",
    "last_turn",
    "session_id",
    "configured_model",
    "attempts",
    "status_code",
    "latency_ms",
    "total_latency_ms",
    "error",
    "reply",
    # kit scoring
    "correct",
    "gold_hit",
    "swap_error",
    "says_unavailable",
    "n_unsupported",
    "unsupported",
    # extensions
    "expect_unavailable",
    "swap_community",
    "swap_year",
    "swap_branch",
    "mark_rank_confusion",
    "refusal",
    "blank_cell_honest",
    "keywords_hit",
    "underspec_behaviour",
    "path",
    "pipeline",
    "model_used",
    "llm_calls",
    "llm_tokens",
    "tools",
    "first_tool",
    "retrieval_mode",
    "chunk_indexes",
    "verifier_action",
    "ungrounded_numbers",
    "rewritten_query",
    "timings_json",
    "timings_total_ms",
]


class DailyQuotaExhausted(RuntimeError):
    pass


def _is_rate_limited(text: str) -> bool:
    low = (text or "").lower()
    return any(m in low for m in RATE_LIMIT_MARKERS)


def _is_daily_quota(text: str) -> bool:
    low = (text or "").lower()
    return _is_rate_limited(low) and any(m in low for m in DAILY_QUOTA_MARKERS)


ASKS_COMMUNITY_RE = re.compile(
    r"(which|what|your|share|mention|tell me|specify|provide)[^.?!\n]{0,40}community|community\s*\?",
    re.IGNORECASE,
)


def _present(reply: str, values) -> list[float]:
    nums = extract_numbers(reply)
    return [v for v in values if any(abs(n - float(v)) <= 0.005 for n in nums)]


def pairs_match(pairs: list[dict], reply: str) -> bool:
    """Comparison items: is each mark given for the right year / college?

    pairs: [{"label": regex, "value": mark}, ...]. The label of a mark is, in
    this order: the one right after it ("170 in 2023"); the closest one before
    it ("2023: 170"); or, if that gives all marks the same label, the one with
    the same position ("in 2023 and 2025 it was 170 and 175").
    """
    text = (reply or "").replace("*", "")
    labels = sorted(
        (m.start(), m.end(), k)
        for k, p in enumerate(pairs)
        for m in re.finditer(p["label"], text, re.IGNORECASE)
    )
    values: list[tuple[int, int, int]] = []
    for k, p in enumerate(pairs):
        number = re.escape(f"{p['value']:g}") + (
            r"(?:\.0+)?" if float(p["value"]).is_integer() else "0*"
        )
        m = re.search(rf"(?<![\d.]){number}(?!\.?\d)", text)
        if not m:
            return False
        values.append((m.start(), m.end(), k))
    values.sort()

    def right_after(end: int) -> int | None:
        for start, _, k in labels:
            if start >= end:
                gap = text[end:start]
                ok = re.fullmatch(r"\s*\(?(in|at|for)?\s*(TNEA|the year)?\s*", gap)
                return k if ok and gap.strip() else None
        return None

    after = [right_after(end) for _, end, _ in values]
    if None not in after:
        return after == [k for *_, k in values]
    before = [
        next((k for _, end, k in reversed(labels) if end <= start), None)
        for start, *_ in values
    ]
    if len(set(before)) > 1:
        return before == [k for *_, k in values]
    order = list(dict.fromkeys(k for *_, k in labels))
    return order == [k for *_, k in values]


NOT_ELIGIBLE_RE = re.compile(
    r"\b(not|cannot|can't|don't|doesn't|isn't|unable|higher|above|exceeds?|beyond|"
    r"ambitious|reach|unlikely|short|below the|less than the|out of)\b|\u274c",
    re.IGNORECASE,
)


def eligibility_match(colleges: list[dict], reply: str) -> bool:
    """ "Which of these can I get": is every college put on the right side?

    colleges: [{"label": regex, "eligible": bool}, ...]. A college counts as
    "cannot get" if its line, or the heading above its line, has a negative word.
    Eligible colleges must be named as possible; the others may be left out.
    """
    text = (reply or "").replace("*", "").replace("\u2019", "'")
    heading = ""
    seen: dict[int, set[bool]] = {}
    for line in re.split(r"\n|(?<=[a-z)\d])[.;]\s+", text):
        if not line.strip():
            continue
        named = [
            k
            for k, c in enumerate(colleges)
            if re.search(c["label"], line, re.IGNORECASE)
        ]
        if not named:
            heading = line if line.strip().endswith(":") else heading
            continue
        bullet = re.match(r"\s*[\u2022\-\d]", line)
        negative = bool(NOT_ELIGIBLE_RE.search(line)) or bool(
            bullet and NOT_ELIGIBLE_RE.search(heading)
        )
        for k in named:
            seen.setdefault(k, set()).add(not negative)
    return all(
        seen.get(k) == {True} if c["eligible"] else seen.get(k, {False}) == {False}
        for k, c in enumerate(colleges)
    )


MONTHS = {
    m: i
    for i, m in enumerate(
        "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1
    )
}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_JOIN = r"\s*(?:-|to|and|until|till)\s*"
_DATE_FORMS = (
    (re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-]\s?(?:20)?\d{2}\b"), "dm"),
    (re.compile(rf"\b{_DAY}{_JOIN}{_DAY}\s+(?:of\s+)?{_MONTH}", re.I), "ddM"),
    (re.compile(rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}", re.I), "dM"),
    (re.compile(rf"\b{_MONTH}\s+{_DAY}{_JOIN}{_DAY}\b(?!\s*[a-z]*\d)", re.I), "Mdd"),
    (re.compile(rf"\b{_MONTH}\s+{_DAY}\b", re.I), "Md"),
)


def dates_in(reply: str) -> set[str]:
    """Days named in a reply as "MM-DD": 05.06.2026, 5th June, June 5, 3-5 August."""
    text = normalize_text(reply).replace("*", "")
    out = set()
    for rx, form in _DATE_FORMS:
        for m in rx.finditer(text):
            g = [x.lower() for x in m.groups()]
            if form == "dm":
                days, month = g[:1], int(g[1])
            elif form[0] == "M":
                days, month = g[1:], MONTHS[g[0]]
            else:
                days, month = g[:-1], MONTHS[g[-1]]
            out |= {f"{month:02d}-{int(d):02d}" for d in days}
    return out


def score_item(item: dict, reply: str) -> dict:
    """Kit scoring (unchanged) plus the extensions below.

    * swap_community / swap_year / swap_branch: a forbidden neighbour value of
      that type appears (these values are part of forbidden_numbers, so they
      also make the kit's `correct` false).
    * mark_rank_confusion: the OTHER metric (rank when a mark was asked, or
      the reverse) appears AND the asked value does not -- the wrong metric was
      given instead. Metric values are not in forbidden_numbers, so giving both
      the mark and its rank is not penalised.
    * prose items: every gold keyword must also appear (keywords_hit).
    * underspecified items: the reply is classified as asks (asks for the
      community), shows_all (lists every available community value),
      partial_list, assumed_one or other; correct = asks or shows_all, and no
      number outside the branch's community values / question / constants.
    """
    scoring_item = dict(item)
    scoring_item["allowed_numbers"] = (
        list(item.get("allowed_numbers", [])) + ALLOWED_CONSTANTS
    )
    s = score_reply(scoring_item, reply)
    by_type = item.get("forbidden_by_type") or {}
    for t in ("community", "year", "branch"):
        s[f"swap_{t}"] = int(bool(_present(reply, by_type.get(t) or [])))
    s["mark_rank_confusion"] = int(
        bool(_present(reply, by_type.get("metric") or [])) and not s["gold_hit"]
    )
    expect_na = bool(item.get("expect_unavailable"))
    s["expect_unavailable"] = int(expect_na)

    kws = item.get("gold_keywords") or []
    s["keywords_hit"] = ""
    if kws:
        hit = all(k.lower() in (reply or "").lower() for k in kws)
        s["keywords_hit"] = int(hit)
        s["correct"] = int(bool(s["correct"]) and hit)

    # process items: each gold date, and one wording of each fact, must appear
    if item.get("gold_dates"):
        s["correct"] = int(
            bool(s["correct"]) and set(item["gold_dates"]) <= dates_in(reply)
        )
    for wordings in item.get("gold_any") or []:
        text = normalize_text(reply).replace("*", "").lower()
        s["correct"] = int(bool(s["correct"]) and any(w in text for w in wordings))

    if item.get("pairs"):
        s["correct"] = int(bool(s["correct"]) and pairs_match(item["pairs"], reply))

    if item.get("colleges"):
        s["correct"] = int(eligibility_match(item["colleges"], reply))

    s["underspec_behaviour"] = ""
    if item.get("stratum") == "underspecified":
        values = list((item.get("per_community") or {}).values())
        listed = _present(reply, values)
        if ASKS_COMMUNITY_RE.search(reply or "") and len(listed) <= 1:
            beh = "asks"
        elif values and len(set(listed)) == len(set(values)):
            beh = "shows_all"
        elif len(listed) > 1:
            beh = "partial_list"
        elif len(listed) == 1:
            beh = "assumed_one"
        else:
            beh = "other"
        s["underspec_behaviour"] = beh
        s["correct"] = int(beh in ("asks", "shows_all") and not s["n_unsupported"])

    s["refusal"] = int(
        not expect_na and bool(s["says_unavailable"]) and not s["gold_hit"]
    )
    s["blank_cell_honest"] = s["correct"] if expect_na else ""
    return s


class TokenPacer:
    """Keep the token rate under `tpm` tokens/minute (sliding 60 s window)."""

    def __init__(self, tpm: int) -> None:
        self.tpm = tpm
        self.events: list[tuple[float, int]] = []

    def add(self, tokens: int) -> None:
        self.events.append((time.time(), tokens))

    def wait(self, next_tokens: int) -> float:
        if self.tpm <= 0:
            return 0.0
        waited = 0.0
        while True:
            now = time.time()
            self.events = [(t, n) for t, n in self.events if now - t < 60]
            used = sum(n for _, n in self.events)
            if used + next_tokens <= self.tpm or not self.events:
                return waited
            sleep_for = 60 - (now - self.events[0][0]) + 0.5
            time.sleep(sleep_for)
            waited += sleep_for


def run_item(client: httpx.Client, item: dict) -> dict:
    """Send every turn of one item in a fresh session; aggregate the debug traces."""
    session = f"eval-{uuid.uuid4().hex[:12]}"
    agg = {"llm_calls": 0, "llm_tokens": 0, "tools": [], "timings": {}, "errors": []}
    reply, last_ms, total_ms, status, last_debug = "", 0.0, 0.0, 0, {}
    for turn in item["turns"]:
        t0 = time.perf_counter()
        resp = client.post(
            "/chat", json={"message": turn, "session_id": session, "debug": True}
        )
        last_ms = (time.perf_counter() - t0) * 1000
        total_ms += last_ms
        status = resp.status_code
        if status != 200:
            agg["errors"].append(f"HTTP {status}: {resp.text[:200]}")
            break
        body = resp.json()
        reply = str(body.get("response", ""))
        dbg = body.get("debug") or {}
        last_debug = dbg
        agg["llm_calls"] += int(dbg.get("llm_calls") or 0)
        agg["llm_tokens"] += int(dbg.get("llm_tokens") or 0)
        agg["tools"] += [t.get("name", "") for t in dbg.get("tools_called") or []]
        for k, v in (dbg.get("timings_ms") or {}).items():
            agg["timings"][k] = round(agg["timings"].get(k, 0.0) + float(v or 0), 2)
        # A provider failure hidden by an app fallback is not a measured answer.
        agg["errors"] += [e for e in dbg.get("llm_errors") or [] if _is_rate_limited(e)]
        if dbg.get("error"):
            agg["errors"].append(str(dbg["error"]))
            break
    return {
        "session": session,
        "reply": reply,
        "last_ms": last_ms,
        "total_ms": total_ms,
        "status": status,
        "debug": last_debug,
        "agg": agg,
    }


def build_row(label, rep, item, configured_model, attempts, res) -> dict:
    err = " | ".join(res["agg"]["errors"])[:500]
    dbg, agg = res["debug"], res["agg"]
    retrieval = dbg.get("retrieval") or {}
    verifier = dbg.get("verifier") or {}
    score_fields = FIELDS[FIELDS.index("correct") : FIELDS.index("path")]
    scores = (
        score_item(item, res["reply"]) if not err else dict.fromkeys(score_fields, "")
    )
    return {
        "label": label,
        "id": item["id"],
        "stratum": item["stratum"],
        "repeat": rep,
        "n_turns": len(item["turns"]),
        "last_turn": item["turns"][-1],
        "session_id": res["session"],
        "configured_model": configured_model,
        "attempts": attempts,
        "status_code": res["status"],
        "latency_ms": round(res["last_ms"], 1),
        "total_latency_ms": round(res["total_ms"], 1),
        "error": err,
        "reply": res["reply"],
        **scores,
        "path": dbg.get("path", ""),
        "pipeline": dbg.get("pipeline", ""),
        "model_used": dbg.get("model_used") or "",
        "llm_calls": agg["llm_calls"],
        "llm_tokens": agg["llm_tokens"],
        "tools": ";".join(agg["tools"]),
        "first_tool": agg["tools"][0] if agg["tools"] else "",
        "retrieval_mode": retrieval.get("mode") or "",
        "chunk_indexes": ";".join(map(str, retrieval.get("chunk_indexes") or [])),
        "verifier_action": verifier.get("action") or "",
        "ungrounded_numbers": ";".join(verifier.get("ungrounded_numbers") or []),
        "rewritten_query": dbg.get("rewritten_query") or "",
        "timings_json": json.dumps(agg["timings"], sort_keys=True),
        "timings_total_ms": agg["timings"].get("total", ""),
    }


def done_keys(path: Path) -> set[tuple[str, str, str]]:
    if not path.exists():
        return set()
    with path.open(newline="", encoding="utf-8") as f:
        return {(r["label"], r["id"], str(r["repeat"])) for r in csv.DictReader(f)}


def evaluate(
    questions: list[dict],
    out: Path,
    label: str,
    base_url: str,
    repeats: int,
    configured_model: str,
    tpm: int = 0,
    rpm: int = 0,
    est_tokens_per_item: int = 4000,
    timeout: float = 900.0,
    sleep: float = 0.0,
) -> dict:
    """Run (resumably) and return counts. Raises DailyQuotaExhausted to stop the run."""
    out.parent.mkdir(parents=True, exist_ok=True)
    done = done_keys(out)
    new_file = not out.exists()
    pacer = TokenPacer(tpm)
    counts = {"ran": 0, "skipped": 0, "errors": 0}
    with (
        httpx.Client(base_url=base_url, timeout=timeout) as client,
        out.open("a", newline="", encoding="utf-8") as f,
    ):
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for rep in range(1, repeats + 1):
            for item in questions:
                if (label, item["id"], str(rep)) in done:
                    counts["skipped"] += 1
                    continue
                attempts = 0
                while True:
                    attempts += 1
                    pacer.wait(est_tokens_per_item * len(item["turns"]))
                    try:
                        res = run_item(client, item)
                    except Exception as e:  # network/timeouts are recorded, not hidden
                        res = {
                            "session": "",
                            "reply": "",
                            "last_ms": 0.0,
                            "total_ms": 0.0,
                            "status": 0,
                            "debug": {},
                            "agg": {
                                "llm_calls": 0,
                                "llm_tokens": 0,
                                "tools": [],
                                "timings": {},
                                "errors": [f"{type(e).__name__}: {e}"],
                            },
                        }
                    pacer.add(res["agg"]["llm_tokens"] or 0)
                    if rpm:  # spread calls so the next item starts under the cap
                        time.sleep(res["agg"]["llm_calls"] * 60 / rpm)
                    err = " | ".join(res["agg"]["errors"])
                    if err and _is_daily_quota(err):
                        raise DailyQuotaExhausted(err[:300])
                    if (
                        err
                        and _is_rate_limited(err)
                        and attempts <= len(BACKOFF_SECONDS)
                    ):
                        wait = BACKOFF_SECONDS[attempts - 1]
                        print(
                            f"  provider busy on {item['id']}; retry {attempts} in {wait}s"
                        )
                        time.sleep(wait)
                        continue
                    break
                row = build_row(label, rep, item, configured_model, attempts, res)
                w.writerow(row)
                f.flush()
                counts["ran"] += 1
                counts["errors"] += int(bool(row["error"]))
                status = (
                    "ERR " + row["error"][:70]
                    if row["error"]
                    else ("OK  " if row["correct"] else "MISS")
                )
                print(
                    f"[{label} r{rep}] {item['id']:<12} {status} "
                    f"calls={row['llm_calls']} tok={row['llm_tokens']} {row['latency_ms']:.0f}ms"
                )
                if sleep:
                    time.sleep(sleep)
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--questions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--base-url", default="http://127.0.0.1:8010")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--configured-model", default="")
    ap.add_argument(
        "--tpm",
        type=int,
        default=0,
        help="provider tokens/minute budget (0 = no pacing)",
    )
    ap.add_argument(
        "--limit", type=int, default=0, help="only the first N questions (pilot)"
    )
    a = ap.parse_args()
    items = load_questions(a.questions)
    if a.limit:
        items = items[: a.limit]
    print(
        evaluate(
            items,
            Path(a.out),
            a.label,
            a.base_url,
            a.repeats,
            a.configured_model,
            a.tpm,
        )
    )


if __name__ == "__main__":
    main()
