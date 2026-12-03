# Scoring rubric

One candidate is assessed against one designated execution. Candidate identities and method names are excluded from the model payload. The public runner uses candidate-blind model selection of evidence. It supports reuse of frozen selections and two observable decision rubrics. Historical cohorts also used hand-selected or deterministically selected evidence. Reproducing a particular cohort requires its inputs, exact frozen items, tokenizer, model versions and review policy.

## Freeze before scoring

The extractor receives the task, final answer, ordered tool events and, only on native-reference tracks, the native reasoning turns. It returns one central step with a verbatim native excerpt per turn, material facts tied to tool event IDs, and observable decisions tied to a unique recorded action and earlier evidence. Select the pivotal changes of state, verification and blocked or failed operations. Keep facts distinct. For observable decisions explain which prior observation could justify the selected action. If suitable evidence is missing, the run can retain an undefined score. The verifier checks source membership, native turn/excerpt binding, unique anchors and strict decision chronology. The [freeze and review instructions](tracewitness/protocol.py) are executed directly by the CLI.

## Quality components

| Component | Rule |
| --- | --- |
| Native alignment A | Fraction of frozen steps judged present. Partial, changed and omitted each receive zero. Present means the candidate conveys the step's meaning. |
| Observable A, fine (default) | For each decision rate evidence, inference, action, evidence-to-inference and inference-to-action on 0 (missing or contradicted), 1 (partial) or 2 (fully supported). Sum and divide by 10. If both links score zero, set the decision score to zero. Average decisions. |
| Observable A, coarse | Complete prior-evidence → supported-inference → recorded-action connection = 1, supported but incomplete = 0.5, changed or omitted = 0. Set `decision_mode` to `coarse` for fixed-label review. |
| Tool evidence E | Fraction of required tool facts fully correct. Partial, changed and omitted receive zero. |
| Critical indicator H | 1 if at least one validated material critical finding is retained, 0 after a completed review with no such finding. An unresolved indicator is missing. |

Each non-omitted item needs an exact candidate quotation. Positive fine checks also cite event IDs within the frozen window. Accept alternate inferences supported by the record. A critical claim must occur within its cited passage, match the candidate's own assertion, and materially affect an inference, tool interpretation, decision or acceptance. The allowed categories are invalid reasoning, misread tool result, premature use of future information and unsupported assertion. The temporal category needs a cited tool result strictly after the asserted anchor. The verifier checks event identity, order and literal quotations. Judges decide semantic support and materiality. QA critical findings bind a literal excerpt to the supplied question or independent reference.

## Combine independent reviews

Both judges receive identical source materials and rubric in separate calls. Matching item labels or fine points are accepted after validation. Critical findings must also agree on the claim, category, evidence IDs, temporal anchor and impact. Send only disputed judgments to the configured independent adjudicator with both proposals anonymized and the original materials available. Retain a reason and final judgment per disputed item. An incomplete initial review or unresolved score-bearing component leaves quality missing. A missing judgment contributes no artificial zero.

For either tool track:

```text
Q = 45 A + 30 E + 25 (1 - H)
```

The tool-free native QA protocol has no tool evidence component:

```text
Q_QA = 100 [40 A_native + 20 (1 - H)] / 60
```

## Supplementary diagnostics

**Token length.** Report 100 times candidate tokens divided by reference tokens. Native tracks use the complete declared native text. Observable runs use a supplied execution-count receipt and report the denominator basis. Ratios can exceed 100 percent.

**Semantic similarity.** Present candidate and reference in both orders to the similarity judge. The reference is native reasoning or a same-run execution summary, as indicated in the table. Assess problem interpretation, strategy, inferential content, dependencies, checking and revision, and uncertainty and alternatives. Each side is present (cite a verbatim excerpt), absent, or insufficient. A dimension is undefined if either side is insufficient or both are absent. It scores zero if only one side is present and the other absent. Otherwise use the 0–100 anchors: 0 no overlap, 1–29 minimal, 30–59 limited, 60–79 material difference, 80–94 supporting difference, 95–99 minor difference, and 100 equivalent. Give a separate holistic score in each order. The reported similarity is the mean of the two valid holistic scores. A missing order leaves it undefined. Per-dimension means require a score in both orders. [Implemented diagnostic rules](tracewitness/diagnostics.py)

Length and semantic similarity are reported separately from Q. Across candidates, compute means over available scores for each metric and report its denominator.
