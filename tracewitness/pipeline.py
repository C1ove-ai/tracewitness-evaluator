"""Run the three scoring tracks and export one row per candidate."""
import csv
from io import StringIO
from statistics import mean

from .diagnostics import DIMENSIONS, SEMANTIC, length, sha, similarity
from .protocol import FREEZE, REVIEW, decision_anchors, evidence, frozen, need, obj, score, signature, string, validate_item
from .runtime import CallError, atomic, digest, save

ADJUDICATE = """Independently resolve only the listed disputed IDs using the original evidence,
candidate and anonymous proposed judgments. Return an object keyed by exactly those IDs. Each
entry has ruling (a valid review item, or null if unresolved) and rationale (nonempty text).
Use the same review rules below; preserve uncertainty. """ + REVIEW


def resolve(client, source, items, cot, mode, audit):
    packet = {"execution": source, "rubric": items, "candidate": cot, "decision_mode": mode}
    if source["track"] == "observable" and mode == "fine":
        packet["score_anchors"] = {k: decision_anchors(v) for k, v in items.items() if k.startswith("D")}
    keys = [*items, "H"]

    def review(value):
        obj(value, keys)
        for k in keys:
            validate_item(k, value[k], items, source, cot, mode)
        return value

    reviews = {}
    for role in ("judge_a", "judge_b"):
        try:
            reviews[role] = client.call(role, "review", REVIEW, packet, review)
        except CallError as exc:
            audit["errors"][role] = str(exc)
    audit["reviews"] = reviews
    if len(reviews) != 2:
        return {}
    left, right = reviews.values()
    final, disputes = {}, {}
    for key in keys:
        if left[key] is not None and signature(key, left[key], mode) == signature(key, right[key], mode):
            final[key] = left[key]
        else:
            options = [left[key], right[key]]
            # No persistent reviewer ordering or identities in the adjudication packet.
            disputes[key] = sorted(options, key=digest)
    audit["disputed_ids"] = list(disputes)
    if disputes:
        def adjudicate(value):
            obj(value, disputes)
            for key, ruling in value.items():
                obj(ruling, ("ruling", "rationale"))
                string(ruling["rationale"])
                validate_item(key, ruling["ruling"], items, source, cot, mode)
            return value
        try:
            rulings = client.call("adjudicator", "adjudication", ADJUDICATE,
                                  {**packet, "anonymous_proposals": disputes}, adjudicate)
            audit["rulings"] = rulings
            final.update({k: r["ruling"] for k, r in rulings.items()})
        except CallError as exc:
            audit["errors"]["adjudication"] = str(exc)
    return final


def semantic_pair(client, task, cot, reference, audit):
    orders = {}
    if reference is not None:
        for order, x, y in (("XY", cot, reference), ("YX", reference, cot)):
            try:
                orders[order] = client.call("similarity", "semantic_" + order, SEMANTIC,
                    {"question": task, "X": x, "Y": y, "dimensions": DIMENSIONS},
                    lambda value: similarity(value, x, y))
            except CallError as exc:
                audit["errors"]["semantic_" + order] = str(exc)
    audit["semantic_orders"] = orders
    result = {"similarity_100": None, **{"sim_" + k: None for k in DIMENSIONS}}
    if len(orders) == 2:
        result["similarity_100"] = mean(r["holistic"] for r in orders.values())
        for k in DIMENSIONS:
            scores = [r["dimensions"][k]["score"] for r in orders.values()]
            if None not in scores:
                result["sim_" + k] = mean(scores)
    result["similarity_status"] = ("missing_reference" if reference is None else
                                   "scored" if len(orders) == 2 else "incomplete_reviews")
    return result


def evaluate(cases, client, count, basis, supplied=None):
    rows, audits, rubrics = [], [], {}
    mode = client.config["decision_mode"]
    for case in cases:
        track = case["track"]
        source = evidence(case)
        freeze_error = None
        if supplied is not None:
            record = supplied.get(case["id"], {})
            need(record.get("execution_sha256") == digest(source), "Imported rubric belongs to a different execution")
            items = frozen(record["selection"], source)
            need(digest(items) == record["rubric_sha256"], "Imported rubric digest differs")
        else:
            try:
                items = client.call("freeze", "freeze", FREEZE, source, lambda v: frozen(v, source))
            except CallError as exc:
                items, freeze_error = {}, str(exc)
        if items:
            selection = {g: [v for k, v in items.items() if k.startswith(prefix)]
                         for g, prefix in (("steps", "S"), ("facts", "F"), ("decisions", "D"))}
            rubrics[case["id"]] = {"execution_sha256": digest(source), "rubric_sha256": digest(items),
                                   "selection": selection}
        native = "\n".join(case["native_turns"]) if track != "observable" else None
        reference = native if native is not None else case.get("execution_summary")
        ref_kind = "native_cot" if native is not None else "execution_summary" if reference is not None else "none"
        for candidate in case["candidates"]:
            cot = candidate["cot"]
            audit = {"case_id": case["id"], "candidate_id": candidate["id"], "errors": {},
                     "execution_sha256": digest(source), "candidate_sha256": sha(cot),
                     "semantic_reference_sha256": sha(reference) if reference is not None else None,
                     "frozen_items": items, "rubric_sha256": digest(items) if items else None}
            if freeze_error:
                audit["errors"]["freeze"] = freeze_error
            final = resolve(client, source, items, cot, mode, audit) if items else {}
            audit["final"] = final
            values = score(items, final, track, mode)
            status = ("scored" if values["quality_100"] is not None else "freeze_failed" if freeze_error else
                      "review_failed" if len(audit.get("reviews", {})) != 2 else "unresolved")
            rows.append({"case_id": case["id"], "candidate_id": candidate["id"], "track": track,
                         "decision_mode": mode if track == "observable" else "", "quality_status": status,
                         **values, **length(case, cot, count, basis), "similarity_reference": ref_kind,
                         **semantic_pair(client, case["task"], cot, reference, audit)})
            audits.append(audit)
    return rows, audits, rubrics


def export(out, rows, audits, rubrics, manifest):
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    save(out / "audit.json", audits)
    save(out / "rubrics.json", rubrics)
    save(out / "scores.json", rows)
    atomic(out / "scores.csv", buffer.getvalue().encode("utf-8"))
    save(out / "manifest.json", {**manifest, "planned": len(rows),
         "quality_scored": sum(r["quality_100"] is not None for r in rows),
         "length_scored": sum(r["length_ratio_pct"] is not None for r in rows),
         "similarity_scored": sum(r["similarity_100"] is not None for r in rows), "scores_sha256": digest(rows)})
