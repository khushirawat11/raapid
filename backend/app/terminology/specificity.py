"""P2D: deterministic specificity rules for the official subset concepts.

Each concept is evaluated on the verified wording only. A missing element is never assumed (for example, no acuity is
read into a heart failure note that does not state one). A more specific code is returned only when every element it
needs is documented. Anything that would need a coder's judgment returns HUMAN_REVIEW_REQUIRED with the reason.

The code values come from subset_rules.json (checked against the official snapshot), not from this file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from ..schemas.models import CodingStatus as S
from .rules import SubsetRules

# ---------------------------------------------------------------- wording
_HTN = re.compile(r"hypertens\w*|\bhtn\b", re.I)
_HTN_SECONDARY_PREFIX = re.compile(r"(pulmonary|portal|intracranial|ocular)\s+(arterial\s+)?$", re.I)
_HF = re.compile(r"heart failure|\bchf\b|\bhfref\b|\bhfpef\b|congestive heart", re.I)
_HF_COMBINED = re.compile(r"\bcombined\b", re.I)
_HF_SYS = re.compile(r"systolic|\bhfref\b|reduced ejection fraction", re.I)
_HF_DIA = re.compile(r"diastolic|\bhfpef\b|preserved ejection fraction|normal ejection fraction", re.I)
_HF_ANCHOR = re.compile(r"heart failure|\bchf\b|systolic|diastolic|\bhfref\b|\bhfpef\b|ejection fraction|congestive", re.I)
_ACUITY_WORD = re.compile(r"acute on chronic|\bacute\b|\bchronic\b(?!\s+(kidney|obstructive|liver|pain|lung|renal))", re.I)

_CKD = re.compile(r"chronic kidney disease|\bckd\b|end[- ]stage (renal|kidney) disease|\besrd\b", re.I)
_STAGES = [
    ("esrd", re.compile(r"end[- ]stage (renal|kidney) disease|\besrd\b", re.I)),
    ("3b", re.compile(r"stage\s*3\s*b\b", re.I)),
    ("3a", re.compile(r"stage\s*3\s*a\b", re.I)),
    ("3", re.compile(r"stage\s*3\b(?!\s*[ab]\b)", re.I)),
    ("1", re.compile(r"stage\s*1\b", re.I)),
    ("2", re.compile(r"stage\s*2\b", re.I)),
    ("4", re.compile(r"stage\s*4\b", re.I)),
    ("5", re.compile(r"stage\s*5\b", re.I)),
]
_DM = re.compile(r"\bdiabet\w*", re.I)
_T2 = re.compile(r"type\s*(2|ii)\b|\bt2dm\b", re.I)
_T1 = re.compile(r"type\s*(1|i)\b|\bt1dm\b", re.I)

_COPD = re.compile(r"chronic obstructive (pulmonary|airway|lung) disease|\bcopd\b", re.I)
_NEG_EXAC = re.compile(r"\b(no|without|absence of|free of)\s+(acute\s+)?(exacerbation|decompensation)\b", re.I)
_EXAC = re.compile(r"exacerbation|decompensat", re.I)
_STABLE = re.compile(r"\bstable\b", re.I)
_INFECTION = re.compile(r"pneumonia|bronchitis|lower respiratory infection|respiratory infection", re.I)

_MI = re.compile(r"myocardial infarction|\bstemi\b|\bnstemi\b|heart attack|non[- ]?st[- ]?elevation|non[- ]?stemi|st[- ]elevation", re.I)
_PAST_MI = re.compile(r"\b(old|history of|prior|previous|past|remote|healed)\b[^.;]{0,25}?(myocardial infarction|\bmi\b|stemi|heart attack)", re.I)
_SITE = re.compile(r"anterior|inferior|lateral|posterior|septal|\bLAD\b|\bRCA\b|circumflex|left main|\bwall\b", re.I)
_NSTEMI = re.compile(r"\bnstemi\b|\bnon[- ]?st[- ]?elevation|\bnon[- ]?stemi\b", re.I)
_STEMI = re.compile(r"(?<!non-)(?<!non )\bstemi\b|(?<!non-)(?<!non )\bst[- ]elevation", re.I)

UNCERTAIN_NOTE = ("Only uncertain or possible wording is documented. Outpatient ICD-10-CM guidance generally does not allow "
                  "coding a diagnosis documented as uncertain. Whether that applies depends on the setting. A coder must decide.")


@dataclass
class Outcome:
    status: S
    primary: Optional[str] = None
    additional: Optional[str] = None
    missing: List[str] = field(default_factory=list)     # element keys from subset_rules.json
    reasons: List[str] = field(default_factory=list)     # why a human must decide, or why nothing matched
    basis: str = ""                                       # the rule that produced the code
    # more specific family codes the documentation does not support: (code, missing element, reason). Shown, never suggested.
    rejected: List[Tuple[str, str, str]] = field(default_factory=list)


def htn_documented(texts: Sequence[str]) -> bool:
    """Hypertension wording anywhere in the case, excluding pulmonary, portal and similar secondary forms."""
    for t in texts:
        for m in _HTN.finditer(t):
            if not _HTN_SECONDARY_PREFIX.search(t[max(0, m.start() - 30):m.start()]):
                return True
    return False


def guard_snippets(texts: Sequence[str]) -> List[str]:
    """Only the sentences that mention hypertension, so the tool audit does not store whole notes."""
    out: List[str] = []
    for t in texts:
        for sent in re.split(r"(?<=[.;\n])\s+", t):
            if htn_documented([sent]) and sent.strip() not in out:
                out.append(sent.strip()[:300])
    return out


def _stages(text: str) -> List[str]:
    return [k for k, rx in _STAGES if rx.search(text)]


def _acuity(text: str):
    found = set()
    for m in _ACUITY_WORD.finditer(text):
        window = text[max(0, m.start() - 40): m.end() + 40]
        if not _HF_ANCHOR.search(window):
            continue
        word = m.group(0).lower()
        found.add("acute_on_chronic" if word.startswith("acute on") else "acute" if word == "acute" else "chronic")
    if "acute_on_chronic" in found:
        return "acute_on_chronic"
    if {"acute", "chronic"} <= found:
        return "conflict"
    return next(iter(found)) if found else None


def _rejected(codes: Sequence[str], element: str, reason: str) -> List[Tuple[str, str, str]]:
    return [(c, element, reason) for c in dict.fromkeys(codes)]


def _review(reasons: List[str]) -> Outcome:
    return Outcome(status=S.HUMAN_REVIEW_REQUIRED, reasons=reasons)


_HTN_DIABETIC_NOTE = ("Hypertension is documented in this case. Coding guidance may also require a hypertensive CKD combination "
                      "code (I12.-) with E11.22. This subset does not assign it, so a coder must confirm the full code set.")


def _htn_review() -> Outcome:
    return _review(["Hypertension is documented in this case. ICD-10-CM combination codes (I11, I12, I13) may apply to heart "
                    "failure or chronic kidney disease. This subset does not assign them, so a coder must decide."])


def _eval_heart_failure(rules: SubsetRules, ev: str, ctx: Sequence[str]) -> Outcome:
    if not _HF.search(ev):
        return Outcome(status=S.NO_MATCHING_CANDIDATE, reasons=["The wording does not state heart failure."])
    if htn_documented(list(ctx) + [ev]):
        return _htn_review()
    sys_, dia_, comb = bool(_HF_SYS.search(ev)), bool(_HF_DIA.search(ev)), bool(_HF_COMBINED.search(ev))
    if comb:
        typ = "combined"
    elif sys_ and dia_:
        return _review(["Both systolic and diastolic type wording is documented without 'combined'. A coder must decide the type."])
    elif sys_:
        typ = "systolic"
    elif dia_:
        typ = "diastolic"
    else:
        typ = None
    acuity = _acuity(ev)
    if acuity == "conflict":
        return _review(["Both acute and chronic acuity wording is documented for heart failure. A coder must decide the acuity."])
    codes = rules.codes("heart_failure")
    by = codes["by_type_and_acuity"]
    if typ is None:
        missing = ["type"] + (["acuity"] if acuity is None else [])
        rej = _rejected([by[t]["unspecified"] for t in ("systolic", "diastolic", "combined")], "type", "The type of heart failure is not documented.")
        return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=codes["unspecified_type"], missing=missing, rejected=rej,
                       basis="Official rule: the type (systolic, diastolic, combined) and the acuity select a more specific code. "
                             "The unspecified code is shown because the type is not documented.")
    if acuity is None:
        rej = _rejected([by[typ][a] for a in ("acute", "chronic", "acute_on_chronic")], "acuity", "The acuity of heart failure is not documented.")
        return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=by[typ]["unspecified"], missing=["acuity"], rejected=rej,
                       basis=f"Official rule: {typ} heart failure has acute, chronic and acute-on-chronic codes. Acuity is not documented, so the unspecified {typ} code is shown.")
    return Outcome(status=S.CANDIDATE_FOUND, primary=codes["by_type_and_acuity"][typ][acuity],
                   basis=f"Official rule: {typ} heart failure, {acuity.replace('_', ' ')}, both elements documented.")


def _eval_ckd(rules: SubsetRules, ev: str, ctx: Sequence[str]) -> Outcome:
    if not _CKD.search(ev):
        return Outcome(status=S.NO_MATCHING_CANDIDATE, reasons=["The wording does not state chronic kidney disease."])
    if _DM.search(ev):
        return _review(["Diabetes is documented with chronic kidney disease. ICD-10-CM codes diabetic CKD first (E11.22) under the "
                        "diabetes rules. This CKD concept does not assign that code. Review the diabetes concept."])
    if htn_documented(list(ctx) + [ev]):
        return _htn_review()
    stages = _stages(ev)
    if len(stages) > 1:
        return _review([f"More than one CKD stage is documented ({', '.join(stages)}). A coder must decide the stage."])
    codes = rules.codes("ckd")
    if not stages:
        rej = _rejected(list(codes["stage_codes"].values()), "stage", "The CKD stage is not documented.")
        return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=codes["unspecified"], missing=["stage"], rejected=rej,
                       basis="Official rule: the stage selects N18.1 to N18.6. The unspecified code is shown because no stage is documented.")
    return Outcome(status=S.CANDIDATE_FOUND, primary=codes["stage_codes"][stages[0]],
                   basis=f"Official rule: CKD stage {stages[0]} is documented.")


def _eval_diabetic_ckd(rules: SubsetRules, ev: str, ctx: Sequence[str]) -> Outcome:
    if not (_DM.search(ev) and _CKD.search(ev)):
        return Outcome(status=S.NO_MATCHING_CANDIDATE, reasons=["Diabetes and chronic kidney disease are not both stated."])
    t1, t2 = bool(_T1.search(ev)), bool(_T2.search(ev))
    if t1 and not t2:
        return Outcome(status=S.NO_MATCHING_CANDIDATE,
                       reasons=["Type 1 diabetes is documented. Type 1 codes (E10) are outside this subset."])
    if t1 and t2:
        return _review(["Both type 1 and type 2 diabetes wording is documented. A coder must decide the type."])
    if not t2:
        return _review(["The diabetes type is not stated as type 2. This subset does not default the type, so a coder must confirm it."])
    # Hypertension does not replace E11.22 (the hypertensive CKD code I12.- is an additional code), so E11.22 stays visible.
    htn_note = ([_HTN_DIABETIC_NOTE] if htn_documented(list(ctx) + [ev]) else [])
    stages = _stages(ev)
    if len(stages) > 1:
        return _review([f"More than one CKD stage is documented ({', '.join(stages)}). A coder must decide the stage."])
    codes = rules.codes("diabetic_ckd")
    ckd_codes = rules.codes("ckd")["stage_codes"]
    if not stages:
        rej = _rejected(list(ckd_codes.values()), "stage", "The CKD stage is not documented, so no stage code is assigned.")
        return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=codes["primary"], additional=codes["stage_additional_unspecified"],
                       missing=["stage"], reasons=htn_note, rejected=rej,
                       basis="Official rule: E11.22 needs an additional code for the CKD stage (N18.1 to N18.6). The unspecified code is shown because no stage is documented.")
    return Outcome(status=S.CANDIDATE_FOUND, primary=codes["primary"], additional=ckd_codes[stages[0]], reasons=htn_note,
                   basis=f"Official rule: type 2 diabetes with diabetic CKD (E11.22) and CKD stage {stages[0]} are documented.")


def _eval_copd(rules: SubsetRules, ev: str, ctx: Sequence[str]) -> Outcome:
    if not _COPD.search(ev):
        return Outcome(status=S.NO_MATCHING_CANDIDATE, reasons=["The wording does not state COPD."])
    if _INFECTION.search(ev):
        return _review(["A lower respiratory infection (pneumonia or bronchitis) is documented with COPD. ICD-10-CM assigns a "
                        "combination code (J44.0) and a separate infection code. A coder must decide."])
    affirmative = bool(_EXAC.search(_NEG_EXAC.sub(" ", ev)))
    absent = bool(_NEG_EXAC.search(ev)) or bool(_STABLE.search(ev))
    if affirmative and _STABLE.search(ev):
        return _review(["Both stable and exacerbation wording are documented. A coder must decide the exacerbation status."])
    codes = rules.codes("copd")
    if affirmative:
        return Outcome(status=S.CANDIDATE_FOUND, primary=codes["exacerbation"],
                       basis="Official rule: COPD with (acute) exacerbation (J44.1) is documented.")
    if absent:
        return Outcome(status=S.CANDIDATE_FOUND, primary=codes["unspecified"],
                       basis="Official rule: COPD without exacerbation is documented as absent or stable, so J44.9 is supported.")
    rej = _rejected([codes["exacerbation"]], "exacerbation_status", "Exacerbation status is not documented.")
    return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=codes["unspecified"], missing=["exacerbation_status"], rejected=rej,
                   basis="Official rule: an exacerbation (J44.1) needs to be documented. The unspecified code is shown because exacerbation status is not documented.")


def _eval_acute_mi(rules: SubsetRules, ev: str, ctx: Sequence[str]) -> Outcome:
    if not _MI.search(ev):
        return Outcome(status=S.NO_MATCHING_CANDIDATE, reasons=["The wording does not state a myocardial infarction."])
    if _PAST_MI.search(ev):
        return Outcome(status=S.NO_MATCHING_CANDIDATE,
                       reasons=["A past myocardial infarction is documented (old or history of). Acute MI codes do not apply. The history code (I25.2) is outside this subset."])
    if _SITE.search(ev):
        return _review(["A site is documented for the infarction. The site-specific codes (I21.0x to I21.2x) are not assigned by this subset. A coder must confirm the site."])
    if _T2.search(ev):
        return _review(["Type 2 myocardial infarction is documented. Its code (I21.A1) needs the underlying cause coded. This subset does not assign it."])
    nst, st = bool(_NSTEMI.search(ev)), bool(_STEMI.search(ev))
    if nst and st:
        return _review(["Both STEMI and NSTEMI wording are documented. A coder must decide the type."])
    codes = rules.codes("acute_mi")
    if nst:
        return Outcome(status=S.CANDIDATE_FOUND, primary=codes["nstemi"], basis="Official rule: NSTEMI (I21.4) is documented.")
    if st:
        return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=codes["stemi_unspecified_site"], missing=["site"],
                       basis="Official rule: STEMI has site-specific codes (I21.0x to I21.2x). The unspecified-site code is shown because the site is not documented.")
    rej = _rejected([codes["nstemi"], codes["stemi_unspecified_site"]], "type", "The type (STEMI or NSTEMI) is not documented.")
    return Outcome(status=S.SPECIFICITY_INSUFFICIENT, primary=codes["unspecified"], missing=["type"], rejected=rej,
                   basis="Official rule: the type (STEMI or NSTEMI) selects a more specific code. The unspecified code is shown because the type is not documented.")


_EVALUATORS = {
    "heart_failure": _eval_heart_failure,
    "ckd": _eval_ckd,
    "diabetic_ckd": _eval_diabetic_ckd,
    "copd": _eval_copd,
    "acute_mi": _eval_acute_mi,
}


def evaluate(concept_key: str, rules: SubsetRules, evidence: str, uncertain: str, context: Sequence[str],
             conflict: bool = False) -> Outcome:
    """Apply the subset rule for one concept to the verified wording. ``evidence`` is active or mentioned wording only."""
    if not evidence.strip():
        if uncertain.strip():
            return _review([UNCERTAIN_NOTE])
        return Outcome(status=S.DOCUMENTATION_GAP, reasons=["No verified active wording is available for this concept."])
    if conflict:
        return _review(["Statements about this concept disagree in the record (see the contradiction flags). The system does not "
                        "decide which statement is current, so no code is suggested. A reviewer must resolve the conflict first."])
    fn = _EVALUATORS.get(concept_key)
    if fn is None:
        return Outcome(status=S.OUTSIDE_OFFICIAL_SUBSET, reasons=[f"{concept_key} is outside the official subset."])
    return fn(rules, evidence, context)
