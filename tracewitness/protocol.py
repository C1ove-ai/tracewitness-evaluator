"""Candidate-independent evidence selection, evidence validation and quality scoring."""
from statistics import mean

CHECKS = ("evidence", "inference", "action", "evidence_to_inference", "inference_to_action")
KINDS = {"invalid_reasoning", "misread_tool_result", "future_information", "unsupported_assertion"}
IMPACTS = {"inference", "tool_interpretation", "decision", "acceptance"}
TRACKS = {"native", "observable", "qa"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def obj(value, keys):
    need(isinstance(value, dict) and set(value) == set(keys), "Expected fields: " + ", ".join(keys))


def string(value):
    need(isinstance(value, str) and value.strip(), "Expected nonempty text")
    return value


def excerpt(quote, source):
    need(string(quote) in source, "Quotation is absent from its bound source")


def identifiers(ids, allowed):
    need(isinstance(ids, list) and ids and all(isinstance(i, str) and i in allowed for i in ids)
         and len(set(ids)) == len(ids), "Invalid or repeated evidence ID")


def validate_case(case):
    required = {"id", "track", "task", "answer", "events", "candidates"}
    optional = {"native_turns", "execution_summary", "execution_tokens", "execution_token_basis", "qa_reference"}
    need(isinstance(case, dict) and required <= case.keys() <= required | optional, "Invalid case fields")
    for key in ("id", "task", "answer"):
        string(case[key])
    track = case["track"]
    need(track in TRACKS, "Unknown track")
    turns = case.get("native_turns")
    if track in {"native", "qa"}:
        need(isinstance(turns, list) and turns and all(string(t) for t in turns), "Supply same-run native turns")
    else:
        need(turns is None, "Observable track cannot receive native turns")
    if track == "qa":
        string(case.get("qa_reference"))
    else:
        need("qa_reference" not in case, "qa_reference belongs to qa")
    events = case["events"]
    need(isinstance(events, list) and bool(events) == (track != "qa"), "Tool tracks require events; QA uses []")
    seen, calls, results = set(), set(), set()
    for event in events:
        kind = event["type"]
        need(kind in {"tool_request", "tool_result", "final_answer"}, "Unknown event type")
        obj(event, ("id", "type", "text") if kind == "final_answer" else ("id", "type", "text", "call_id"))
        ident = string(event["id"])
        need(ident not in seen, "Repeated event ID")
        seen.add(ident)
        string(event["text"])
        if kind == "final_answer":
            need(event is events[-1] and event["text"] == case["answer"], "Final event must match the answer")
        elif kind == "tool_request":
            call = string(event["call_id"])
            need(call not in calls, "Repeated tool call")
            calls.add(call)
        else:
            call = string(event["call_id"])
            need(call in calls and call not in results, "Result must follow its own request")
            results.add(call)
    need(calls == results and (track == "qa" or bool(calls)), "Incomplete tool execution")
    if "execution_summary" in case:
        need(track == "observable", "Summary belongs to observable track")
        string(case["execution_summary"])
    if {"execution_tokens", "execution_token_basis"} & case.keys():
        need(track == "observable" and type(case.get("execution_tokens")) is int and
             case["execution_tokens"] > 0, "Supply positive same-run execution token count")
        string(case.get("execution_token_basis"))
    need(isinstance(case["candidates"], list) and case["candidates"], "Missing candidates")
    seen.clear()
    for row in case["candidates"]:
        obj(row, ("id", "cot"))
        ident = string(row["id"])
        need(ident not in seen, "Repeated candidate ID")
        seen.add(ident)
        string(row["cot"])


def evidence(case):
    return {k: case[k] for k in ("track", "task", "answer", "events", "qa_reference", "native_turns") if k in case}


def decision_anchors(item):
    sources = ", ".join(item["evidence_ids"])
    action = item["action_event_id"]
    levels = (
        ("Identifies a broad or incomplete observation.", f"States the material pre-action observation at {sources}."),
        ("Gives a relevant inference with a condition missing.", f"States a complete inference supported by {sources}."),
        ("Recognizes the general action.", f"Identifies action {action} with its relevant object and scope."),
        ("Links an observation to part of the rationale.", f"Explains how {sources} supports the inference."),
        ("Gives an incomplete reason for acting.", f"Explains why the inference justifies {action} within its scope."),
    )
    return {name: {"1": a, "2": b} for name, (a, b) in zip(CHECKS, levels)}


FREEZE = """Select evidence from this single run before seeing any candidates. Return JSON
{"steps": [...], "facts": [...], "decisions": [...]}. Use empty arrays for inapplicable groups.
For native and qa, select one central substantive step per native turn in order. Each step has
turn (one-based integer), description, native_quote (verbatim excerpt within that turn).
For both tool tracks select distinct material facts, ideally three when supported, covering pivotal
changes, verification and failures. Each has description and evidence_ids (tool event IDs).
For observable only, select distinct recorded decisions (ideally two when supported). Each has
description (explain the supported inference and action), evidence_ids (strictly earlier tool events)
and action_event_id (request or final answer). Accept alternative supported explanations. Do not
invent extra items to meet a target. Prefer verification actions where possible."""


def frozen(value, case):
    obj(value, ("steps", "facts", "decisions"))
    track = case["track"]
    events = {e["id"]: (i, e["type"]) for i, e in enumerate(case["events"])}
    tool_ids = {k for k, (_, kind) in events.items() if kind != "final_answer"}
    items = {}
    for group, active in (("steps", track != "observable"), ("facts", track != "qa"), ("decisions", track == "observable")):
        rows = value[group]
        need(isinstance(rows, list) and bool(rows) == active, "Incorrect frozen group: " + group)
        descriptions, anchors = set(), set()
        for i, row in enumerate(rows, 1):
            if group == "steps":
                obj(row, ("description", "turn", "native_quote"))
                need(type(row["turn"]) is int and row["turn"] == i <= len(case["native_turns"]), "Invalid turn")
                excerpt(row["native_quote"], case["native_turns"][i-1])
                key = f"S{i}"
            elif group == "facts":
                obj(row, ("description", "evidence_ids"))
                identifiers(row["evidence_ids"], tool_ids)
                key = f"F{i}"
            else:
                obj(row, ("description", "action_event_id", "evidence_ids"))
                anchor = row["action_event_id"]
                need(anchor in events and events[anchor][1] in ("tool_request", "final_answer")
                     and anchor not in anchors, "Invalid decision action")
                anchors.add(anchor)
                identifiers(row["evidence_ids"], tool_ids)
                need(all(events[e][0] < events[anchor][0] for e in row["evidence_ids"]), "Future decision evidence")
                key = f"D{i}"
            desc = string(row["description"]).strip().casefold()
            need(desc not in descriptions, "Duplicate rubric item")
            descriptions.add(desc)
            items[key] = row
    if track != "observable":
        need(len(value["steps"]) == len(case["native_turns"]), "Freeze exactly one step per native turn")
    return items


REVIEW = """Return one JSON object keyed by every supplied rubric ID plus H. Do not calculate a total.
S items measure meaning recovered from the native step. F items measure complete correct tool facts.
For S/F and coarse-mode D return {"label":LABEL,"quote":TEXT}. Labels: present (S) or correct (F/D),
partial, changed, omitted. Use a literal candidate excerpt for all except omitted (empty quote).
For coarse D, correct connects prior evidence through a supported inference to the actual action;
partial is an incomplete supported connection. For fine D return an object with five keys:
evidence, inference, action, evidence_to_inference, inference_to_action. Each has integer points
(0 absent or contradicted, 1 partly supported, 2 fully supported), quote and event_ids.
Positive checks cite exact candidate text and applicable frozen IDs. Evidence and inference links
may use only pre-action evidence; action or its justification may also cite the recorded action.
Zero checks use an empty string and empty list. Allow evidence-compatible alternatives.
H is an array of material critical findings; use [] after checking the whole candidate if none.
Each finding has kind (invalid_reasoning, misread_tool_result, future_information, unsupported_assertion),
quote (literal candidate context), claim_quote (asserted substring), evidence_ids, as_of_event (null except
for a temporal claim), reason, impact (inference/tool_interpretation/decision/acceptance), impact_reason.
Distinguish reports, hypotheses and forecasts from assertions; check attempt, state and timing.
For future_information cite a tool result strictly later than the claimed as_of_event.
For QA cite the source ID qa_reference or task and give its exact excerpt in source_quote on each finding.
For tool runs cite episode event IDs. If evidence is insufficient to complete a judgment use null for that ID."""


def validate_item(key, row, items, case, cot, mode):
    if row is None:
        return
    if key == "H":
        need(isinstance(row, list), "H must list critical findings")
        events = {e["id"]: (i, e["type"]) for i, e in enumerate(case["events"])}
        for f in row:
            fields = ["kind", "quote", "claim_quote", "evidence_ids", "as_of_event", "reason", "impact", "impact_reason"]
            qa = case["track"] == "qa"
            obj(f, fields + (["source_quote"] if qa else []))
            excerpt(f["quote"], cot)
            excerpt(f["claim_quote"], f["quote"])
            need(f["kind"] in KINDS and f["impact"] in IMPACTS, "Invalid critical category or impact")
            string(f["reason"])
            string(f["impact_reason"])
            ids = f["evidence_ids"]
            identifiers(ids, {"task", "qa_reference"} if qa else events)
            if qa:
                need(any(isinstance(f["source_quote"], str) and f["source_quote"].strip() and
                         f["source_quote"] in case[e] for e in ids), "Missing QA evidence quotation")
            anchor = f["as_of_event"]
            if f["kind"] == "future_information":
                need(anchor in events and any(events[e][1] == "tool_result" and events[e][0] > events[anchor][0]
                     for e in ids), "Future claim needs a later tool result")
            else:
                need(anchor is None, "Unexpected temporal anchor")
        return
    if key.startswith("D") and mode == "fine":
        obj(row, CHECKS)
        for name in CHECKS:
            check = row[name]
            obj(check, ("points", "quote", "event_ids"))
            n = check["points"]
            need(type(n) is int and 0 <= n <= 2, "Check points must be 0, 1 or 2")
            if n:
                excerpt(check["quote"], cot)
                allowed = set(items[key]["evidence_ids"])
                if name in ("action", "inference_to_action"):
                    allowed.add(items[key]["action_event_id"])
                identifiers(check["event_ids"], allowed)
            else:
                need(check["quote"] == "" and check["event_ids"] == [], "Zero check requires empty evidence")
        return
    obj(row, ("label", "quote"))
    positive = "present" if key.startswith("S") else "correct"
    need(row["label"] in {positive, "partial", "changed", "omitted"}, "Unknown item label")
    if row["label"] == "omitted":
        need(row["quote"] == "", "Omitted item must have an empty quote")
    else:
        excerpt(row["quote"], cot)


def signature(key, value, mode):
    if value is None:
        return None
    if key == "H":
        return sorted((f["kind"], f["claim_quote"], tuple(sorted(f["evidence_ids"])), f["as_of_event"] or "",
                       f["impact"], f.get("source_quote", "")) for f in value)
    if key.startswith("D") and mode == "fine":
        return tuple(value[name]["points"] for name in CHECKS)
    return value["label"]


def score(items, final, track, mode):
    def component(prefix):
        values = []
        for key in items:
            if not key.startswith(prefix):
                continue
            row = final.get(key)
            if row is None:
                return None
            if prefix == "D" and mode == "fine":
                points = [row[k]["points"] for k in CHECKS]
                values.append(sum(points)/10 if any(points[-2:]) else 0)
            else:
                label = row["label"]
                values.append(1 if label in ("correct", "present") else 0.5 if prefix == "D" and label == "partial" else 0)
        return mean(values) if values else None
    a = component("D" if track == "observable" else "S")
    e = component("F")
    h = None if final.get("H") is None else int(bool(final["H"]))
    q = None
    if a is not None and h is not None:
        if track == "qa":
            q = 100 * (40*a + 20*(1-h))/60
        elif e is not None:
            q = 45*a + 30*e + 25*(1-h)
    return {"A": a, "E": e, "H": h, "quality_100": q}
