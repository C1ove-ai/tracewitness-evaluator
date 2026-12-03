"""Supplementary metrics. Neither contributes to the quality score."""
from hashlib import sha256
from pathlib import Path
from .protocol import need, obj, excerpt

DIMENSIONS = ("problem_interpretation", "solution_strategy", "inferential_content",
              "reasoning_dependencies", "checking_and_revision", "uncertainty_and_alternatives")
SEMANTIC = """Independently compare texts X and Y on the supplied question. Assess semantic correspondence
even if both texts share an error. Return {"holistic":integer 0..100,"dimensions":{...}}.
Use exactly the six supplied dimension IDs. For each return {"x":{"status":...,"quote":...},
"y":{"status":...,"quote":...},"score":number or null}. Each status is present, absent or insufficient.
Present requires a literal excerpt from its named text. Other statuses require empty quotes.
If either side is insufficient or both absent, score is null. If just one side is absent, score 0.
Otherwise use the rubric: 0 no overlap, 1-29 minimal, 30-59 limited, 60-79 material difference,
80-94 supporting difference, 95-99 minor difference, 100 equivalent. Judge goals and constraints,
method and decomposition, intermediate conclusions, premise-conclusion links, performed checks
and revisions, and concrete alternatives and their disposition. Assign holistic independently
using the same anchors; do not impute undefined dimensions or average them into the holistic score."""


def similarity(value, x, y):
    obj(value, ("holistic", "dimensions"))
    n = value["holistic"]
    need(type(n) is int and 0 <= n <= 100, "Invalid holistic score")
    obj(value["dimensions"], DIMENSIONS)
    for row in value["dimensions"].values():
        obj(row, ("x", "y", "score"))
        statuses = []
        for side, body in (("x", x), ("y", y)):
            evidence = row[side]
            obj(evidence, ("status", "quote"))
            status = evidence["status"]
            need(status in ("present", "absent", "insufficient"), "Invalid semantic evidence status")
            statuses.append(status)
            if status == "present":
                excerpt(evidence["quote"], body)
            else:
                need(evidence["quote"] == "", "Unexpected semantic excerpt")
        s = row["score"]
        if "insufficient" in statuses or statuses == ["absent", "absent"]:
            need(s is None, "Inapplicable dimension must be null")
        else:
            need(type(s) in (int, float) and 0 <= s <= 100 and ("absent" not in statuses or s == 0),
                 "Invalid dimension score")
    return value


def sha(text):
    return sha256(text.encode("utf-8")).hexdigest()


def token_counter(setting, directory):
    if setting == "cl100k_base":
        import tiktoken
        encoding = tiktoken.get_encoding(setting)
        return lambda text: len(encoding.encode_ordinary(text)), setting
    from tokenizers import Tokenizer
    raw = (Path(directory) / setting).read_bytes()
    tokenizer = Tokenizer.from_buffer(raw)
    tokenizer.no_padding()
    tokenizer.no_truncation()
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids), "json-sha256:" + sha256(raw).hexdigest()


def length(case, cot, count, basis):
    n = count(cot)
    if case["track"] == "observable":
        denominator = case.get("execution_tokens")
        reference_basis = case.get("execution_token_basis")
    else:
        denominator = count("\n".join(case["native_turns"]))
        reference_basis = basis
    return {"candidate_tokens": n, "reference_tokens": denominator, "token_basis": basis,
            "reference_token_basis": reference_basis,
            "length_ratio_pct": (100*n/denominator if denominator else None),
            "length_status": ("missing_execution_count" if denominator is None else "empty_reference" if not denominator
                              else "same_basis" if reference_basis == basis else "reported_execution_count_mixed_basis")}
