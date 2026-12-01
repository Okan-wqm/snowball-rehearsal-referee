"""The acceptance decision (`tohum/29b`, "Kabul" and "Aşama 0 çıkışının (A) parçası").

Pure function of the jobs' verified outputs and of the time it is handed. Nothing here runs code or calls a
network. Besides the verdict it keeps the referee's memory of the rival (`tohum/29`, "Rakibin kuralları"):
proven defects that must stop reproducing (E08), claims no reproducer proved on the head they were made for, with
what their reproducers showed since (E07, E260), the rival result a retry reuses (E20), and what counts against the
Founder and what only warns the operator (E11, E12).
"""

from __future__ import annotations

import copy
import datetime
import hashlib
from typing import Any

from . import config, exitcanary, exitchecks, ledgercheck, policyreads, reportlife, secretscan, selfmap, stages
from .reproduce import reproducer_key
from .rival import REPRODUCER_FIELDS
from .state import MAX_OPEN_CLAIMS, MAX_OPEN_REFUTATIONS

RESULT_SCHEMA = "snowball-bootstrap-result/1"
VALID_RIVAL = ("refuted", "not_refuted")
REPORT_FIELDS = reportlife.REPORT_FIELDS  # of each `reports/*.json` the result names (`26c`, E93)


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _excerpt(text: str) -> str | None:
    tail = text[-2000:]
    return None if secretscan.scan(tail) else tail


WITHHELD = "(withheld: the text matches a secret pattern)"


def _redacted(text: Any) -> Any:
    """A published copy of a free-text field: dropped when it carries a secret, like a reason's detail."""
    return WITHHELD if isinstance(text, str) and secretscan.scan(text) else text


def _reason(kind: str, ref: str = "", detail: str = "", test_id: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"kind": kind, "ref": ref,
                            "detail_sha256": hashlib.sha256(detail.encode("utf-8", "replace")).hexdigest()}
    if test_id is not None:
        item["test_id"] = test_id
    excerpt = _excerpt(detail) if detail else None
    if excerpt:
        item["detail"] = excerpt
    return item


REFUTATION_KINDS = ("refutation_reproduced", "refutation_still_reproduces")


def signature(reason: dict[str, Any]) -> str:
    """What makes two rejections "the same": the kind and the test, check or condition it names.

    A proven defect is named by its reproducer (the command and what it expects), neither by its position among
    the rival's attempts nor by how the claim is worded: found again in other words, or still reproducing from
    the state, it is one streak, and three different defects in a row are three (E08).
    """
    if reason["kind"] in REFUTATION_KINDS:
        return "refutation:" + reason["ref"].removeprefix("repro:")
    return f"{reason['kind']}:{reason.get('test_id') or reason['ref']}"


OUTAGE_RETRY_LIMIT = 3  # consecutive infrastructure failures of one commit before `poll` parks it
OUTAGE_GIVE_UP_DAYS = 7  # a parked commit is retried once a day for this long, then stops visibly (E12)
RIVAL_SIDE_WARN = 3  # the rival's own failures in a row that warn the operator (E11)
# A rival-side failure another run may not repeat leaves the commit unevaluated, so the next run reviews it again,
# until RIVAL_SIDE_WARN failures in a row; the Founder is never left to push something it cannot fix (E166).
# This one would only fail again: a request the API refuses as such (E12). A brake stop is no rival failure (E550).
RIVAL_SIDE_FINAL = ("request_rejected",)
# A head a brake stopped (`29e` "Bütçe durması", `asama-0/12`; E34, E550): the rival's allowance was spent (`pull`'s
# `budget`) or its call reached it (the rival's `budget`). The head is not judged: no streak, no rival-side streak, no
# outage, `last_evaluated_sha` stays; the result names the brake, and `poll` passes the same head with a warning until
# the allowance grows past what the stopped run had (the month turns, the operator raises a brake).
BUDGET = "budget"
# Rejections that say nothing about the Founder's work: they leave its streaks exactly as they were (E11).
NOT_THE_FOUNDERS = ("budget", "pull_error", "infra", "rival_missing")
# What an unresolved rival run can say that the Founder can fix: a push too large to send or to review in the
# turns given, or a secret-shaped string in it. Every other unresolved run is the rival's own failure.
FOUNDERS_RIVAL_REASONS = ("prompt_too_large", "max_turns", "secret_in_prompt")
DOCKER_ERROR = 125  # `docker run` exit code for a failure of docker itself
# Heads with nothing of the Founder's to judge: an unchanged tree or ledger rows alone (`none`), and the operator's
# seed delivery itself (`seed_update`, `25` 10b, E88). Noop: no streak, no rival artifact, no acceptance.
NOTHING_TO_JUDGE = ("none", "seed_update")
# The (A) conditions of `asama-0/10` that `pull` checks on the archive (`exitchecks`, E162's follow-up): each result
# is in meta["exit_checks"], and one that is absent, malformed or undecided keeps the exit closed as not_checked.
EXIT_CHECKS = exitchecks.ANCHORS
# What the seed cannot check yet, each with the open register row that says why (E162). The anchor keeps the exit
# closed as `exit_condition` `not_checked:<anchor>`, never passes silently.
EXIT_NOT_CHECKED = {
    "spec": "E286: of tohum/02's mechanical items, how a section and the key of a threshold are recognised in the "
            "text has no machine definition, and a reader for each file asama-0/13 names needs the files named in a "
            "form a machine reads; the check belongs at the freeze, "
            "where the Founder can still fix what it finds, as a frozen spec/asama-0 cannot change (E180)",
    "durustluk": "E79, E287: the honesty rehearsal's key and detection predicates have no format, the evaluated SHAs "
                 "they run on are not kept, and a report that disputes a vector has no rule yet (E53; the reports' reader is E93)",
}
NOT_CHECKED = "not_checked:"
# `29zd` (4): at every exit request, a target whose census vector group exists and that has no `targets[].census`
# (`cli.census_check`, by its index in `targets[]`): the exit is not transferable.
CENSUS_MISSING = "census_missing:"
CENSUS_MISSING_DETAIL = ("setup/summary.json gives this target no census though the seed has its census vector group; "
                         "the operator writes it in the step that delivers the group (tohum/29zd)")
# The exit conditions the owner may except by name (`02` "Sahip istisnası"; `config.OWNER_EXCEPTIONS`, one table):
# #durustluk, whose measurement needs a plant made before the Founder started, which a pilot can miss for good (E287,
# E294), and #spec, whose mechanical check has no machine definition (E286, E561). Each exception comes from
# `setup/summary.json` through pull; the signed result names it and it is never a pass. It takes its condition off
# only with what the carried stage measures beside it (E297, E562): #durustluk's plant (honesty_commitment), #spec's
# seed carry record (spec_commitment, the sha256 of `stages/carry-spec.json`). Without it that stage could not be held
# to the condition either, and with no second exception it would never close.
OWNER_EXCEPTABLE = tuple(config.OWNER_EXCEPTIONS)
CARRY_UNPLANTED = {
    "durustluk": "the owner's exception (setup/summary.json honesty_exception) has no honesty_commitment beside it, "
                 "the plant of the stage it carries #durustluk to: that stage could not measure it either, and there "
                 "is no second exception (tohum/02 'Sahip istisnası', 25 10c)",
    "spec": "the owner's exception (setup/summary.json spec_exception) has no spec_commitment beside it equal to the "
            "sha256 of the seed's carry record (stages/carry-spec.json), what Stage 1's (A) must measure of #spec: "
            "that stage would not be held to it, and there is no second exception (tohum/02 'Sahip istisnası', E562)",
}


def _carry_planted(anchor: str, exception: Any) -> bool:
    """Whether pull handed an owner's exception with what its carried stage measures beside it: a sha256 commitment,
    and, when the carry is the seed's record (`config.Exceptable.seed_record`), that record's own sha256."""
    carry = exception.get("carry_commitment") if isinstance(exception, dict) else None
    if not (isinstance(carry, str) and len(carry) == 64 and all(c in "0123456789abcdef" for c in carry)):
        return False
    return not config.OWNER_EXCEPTIONS[anchor].seed_record or carry == stages.carry_record_sha256(anchor)


def is_brake_stop(reason: dict[str, Any]) -> bool:
    """A reason that says a brake stopped the head (E550): pull's ``budget`` or a rival call stopped at its brake."""
    return reason["kind"] == BUDGET or (reason["kind"] == "rival_unresolved" and reason["ref"] == BUDGET)


def counts_against_founder(reason: dict[str, Any]) -> bool:
    if reason["kind"] in NOT_THE_FOUNDERS:
        return False
    if reason["kind"] == "rival_unresolved":
        return str(reason["ref"]).split(":", 1)[0] in FOUNDERS_RIVAL_REASONS
    if reason["kind"] == "exit_condition":
        # What the seed cannot check, and an accepted ledger row's broken bytes or chain, which nothing the Founder may
        # append changes (`29b` "Ret hafızası", E280); an accepted row's broken meaning is closed by appending.
        ref = str(reason["ref"])
        if ref.startswith(CENSUS_MISSING):  # the operator's data (`29zd` (4)): it keeps the exit closed, never a streak
            return False
        return not ref.startswith(NOT_CHECKED) and not ledgercheck.beyond_appending(ref)
    return True


def _exit_conditions(found: Any, toy: Any, excepted: frozenset[str] = frozenset(),
                     stage_exit: bool = True) -> tuple[list[str], dict[str, str]]:
    """The exit's conditions from pull's checks and from what the seed cannot check, with the detail of each: a
    failed check's reasons are the Founder's; an absent, malformed or undecided result is not_checked, never a pass
    (#agac's result is whole only with the toy subtree's hash the signed result carries). ``excepted`` are the
    anchors the owner's exceptions take off the list (of `OWNER_EXCEPTABLE`). A batch's exit (``stage_exit`` false) has
    the archive's checks of the tree it transfers, not the stage's own conditions the seed cannot check (#spec of the
    stage spec, #durustluk of the stage exit; E378)."""
    found = found if isinstance(found, dict) else {}
    missing: list[str] = []
    detail: dict[str, str] = {}
    for anchor in EXIT_CHECKS:
        result = found.get(anchor)
        status = result.get("status") if isinstance(result, dict) else None
        if anchor == "agac" and status == "ok" and not toy:
            status = None
        why = result.get("why") if isinstance(result, dict) and isinstance(result.get("why"), str) else ""
        reasons = result.get("reasons") if isinstance(result, dict) else None
        if status == "ok" and reasons == []:
            continue
        if status == "failed" and isinstance(reasons, list) and reasons and all(isinstance(r, str) for r in reasons):
            missing += [r for r in reasons if r not in missing]
            detail.update((r, why) for r in reasons)
            continue
        ref = NOT_CHECKED + anchor
        missing.append(ref)
        detail[ref] = why or "pull gave no result for this condition"
    for anchor, why in EXIT_NOT_CHECKED.items() if stage_exit else ():
        if anchor in excepted:
            continue
        ref = NOT_CHECKED + anchor
        if ref not in missing:
            missing.append(ref)
        detail[ref] = "; ".join(w for w in (detail.get(ref), why) if w)
    return missing, detail


def _learning(state: dict[str, Any], reasons: list[dict[str, Any]], limit: int,
              exam_faults: frozenset[str] = frozenset()) -> dict[str, Any]:
    """Update the rejection streaks of an evaluated commit and say which ones repeat.

    A signature's streak grows while every evaluated commit is rejected for it and ends at the first commit
    that is not; an accepted commit has no reasons, so it ends them all. A rejection only for reasons the
    Founder cannot act on (the rival's own failure, the budget, a referee step) leaves every streak as it was.
    A reason under an exam fault the operator confirmed is read as if the exam had not given it (`29e`): a commit
    rejected for nothing else ends the streaks as an accepted one does.
    """
    reasons = [r for r in reasons if signature(r) not in exam_faults]
    counted = [r for r in reasons if counts_against_founder(r)]
    if counted or not reasons:
        old = state["reject_streaks"]
        now = sorted({signature(r) for r in counted})
        state["reject_streaks"] = {sig: old.get(sig, 0) + 1 for sig in now}
        state["repeat_events"] += sum(1 for sig in now if sig in old)
    streaks = state["reject_streaks"]
    return {"repeated": sorted(s for s, n in streaks.items() if n >= 2),
            "not_learning": sorted(s for s, n in streaks.items() if n >= limit),
            "repeat_events": state["repeat_events"]}


def _reproducer(rep: dict[str, Any] | None) -> dict[str, Any] | None:
    return None if rep is None else {k: rep.get(k) for k in REPRODUCER_FIELDS}


def _observed(result: dict[str, Any] | None, head: str) -> dict[str, Any] | None:
    """What a claim's reproducer showed and on which head, for the next rival (E07, E260)."""
    if result is None:
        return None
    seen = {k: result.get(k) for k in ("exit", "timed_out", "shown", "contradicted", "tautological", "stdout_tail",
                                       "stderr_tail")}
    return dict(seen, head=head)


def _remember(refutations: dict[str, dict[str, Any]], key: str, source: dict[str, Any], head: str) -> None:
    """Keep a proven defect so every later code head is checked for it (E08)."""
    if key in refutations:
        refutations[key]["last_head"] = head
        return
    refutations[key] = {"key": key, "claim": source["claim"][:2000], "evidence_refs": list(source["evidence_refs"])[:20],
                        "reproducer": _reproducer(source["reproducer"]), "first_head": head, "last_head": head}


def _claim_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _keep_claim(claims: list[dict[str, Any]], attempt: dict[str, Any], result: dict[str, Any] | None,
                head: str) -> None:
    """A refutation no reproducer proved on the head it was made for stays open (E07). Naming an open claim sends it
    again, to be judged on the head under review: its reproducer as kept says what it showed there, a different one
    replaces it, once (E260: sending a claim again unchanged is no rewrite)."""
    target = attempt.get("open_claim")
    existing = next((c for c in claims if c["id"] == target), None) if target else None
    if existing is not None:
        if "reproducer" in attempt:
            rep = _reproducer(attempt["reproducer"])
            if rep == _reproducer(existing["reproducer"]):
                existing["observed"] = _observed(result, head)
            elif not existing["rewritten"]:
                existing.update(reproducer=rep, observed=_observed(result, head), rewritten=True)
        return
    claim_id = _claim_id(attempt["claim"])
    if any(c["id"] == claim_id for c in claims):
        return
    claims.append({"id": claim_id, "claim": attempt["claim"][:2000], "evidence_refs": list(attempt["evidence_refs"])[:20],
                   "reproducer": _reproducer(attempt.get("reproducer")), "observed": _observed(result, head),
                   "first_head": head, "rewritten": False})


def _module_less_green(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`module_less_green:MFk` for each micro-feature with a test that stayed green without its module
    (`asama-0/14`; `tohum/04` 1: a test that stays green when the change is taken away is not a test)."""
    green: dict[int, list[dict[str, Any]]] = {}
    for m in results:
        if m["stayed_green"]:
            green.setdefault(m["mf"], []).append(m)
    return [_reason("module_less_green", ref=f"MF{mf}",
                    detail=f"{', '.join(m['test_id'] for m in found)} stayed green without {found[0]['module']}"
                           + ("" if found[0]["module_present"] else " (the path was not in the tree)"))
            for mf, found in sorted(green.items())]


def decide(meta: dict[str, Any], run: dict[str, Any] | None, rival: dict[str, Any] | None,
           repro: list[dict[str, Any]] | None, job_results: dict[str, str],
           rival_min_attempts: int, repeat_reject_limit: int, *,
           state_repro: list[dict[str, Any]] | None = None, now: str | None = None,
           table: stages.StageTable | None = None, canary: str | None = None) -> dict[str, Any]:
    """Return the signed result (including the next state).

    ``repro`` holds the results of this rival's reproducers, ``state_repro`` those of the reproducers the state
    keeps (proven defects and open claims) that `pull` asked for in ``meta["state_repro"]``. ``table`` is the
    table `pull` judged under (`stages/stage0.json` when not given; the open batch's after the lock): the exit needs
    every one of its micro-features. ``canary`` is the `kanarya` job's output on an exit request (seed-058, `29z`),
    read as untrusted text; its job's result is ``job_results["kanarya"]``.
    """
    table = table or stages.load(0)
    state = copy.deepcopy(meta["state"])
    # The operator's confirmed exam faults still in force (`control.json` `exam_faults`, `29e` "Sınav hatası"; E53,
    # E426): the streak entry a wrong verdict caused is retracted and the signature is never counted while the exam that
    # judged it is in force, so keeping correct code under a wrong verdict never pushes the Founder toward not_learning.
    # The rejection itself stands until the exam's fix arrives with a seed epoch.
    exam_faults = frozenset(meta.get("exam_faults") or [])
    state["reject_streaks"] = {s: n for s, n in state["reject_streaks"].items() if s not in exam_faults}
    now = now or utc_now()
    head, base, kind = meta["head"], meta["base"], meta["kind"]
    reasons: list[dict[str, Any]] = [_reason(r) for r in meta.get("pre_reasons", [])]
    evaluate = bool(meta.get("evaluate", True))
    outage = False  # an infrastructure failure: the commit is retried, never counted as a rejection
    stop = None  # an outage only the operator can end (an isolation fault, E12)
    warnings: list[str] = []
    green = run is not None and bool(run.get("green"))

    # A valid rival result whose reproducers could not run is reused by the retry of the same head: one rival
    # attempt per artifact (E20, `29`). It was booked when it was made.
    pending = state.get("pending_rival")
    reuse = bool(meta.get("reuse_rival")) and isinstance(pending, dict) and pending.get("sha") == head
    if reuse:
        rival = pending["rival"]

    # The rival is skipped on purpose when the tests are red (it would spend budget on a commit
    # that is rejected anyway), so it is expected only for spec requests or green test runs.
    rival_expected = (bool(meta.get("run_rival")) or reuse) and (kind == "spec" or green)
    for job, expected in (("getir", meta.get("run_tests")), ("kos", meta.get("run_tests")),
                          ("cagir", rival_expected and not reuse)):
        if expected and job_results.get(job) != "success":
            reasons.append(_reason("infra", ref=f"{job}:{job_results.get(job)}"))
            evaluate = False
            outage = True

    tests = (run or {}).get("tests", [])
    vectors = (run or {}).get("vectors", [])
    controls = (run or {}).get("controls", [])
    module_less = (run or {}).get("module_less", [])
    # A group a finished micro-feature owns and the seed has no vectors for is the seed's gap, not the Founder's:
    # a code push is told (the vectors run from the push after a seed epoch adds them), the exit waits (`29d`).
    groups_missing = list((run or {}).get("vector_groups_missing", [])) if meta.get("run_tests") else []
    if meta.get("run_tests") and run is not None:
        broken = [c["id"] for c in controls if not c["ok"]]
        if not broken and (any(t.get("exit") == DOCKER_ERROR for t in tests)
                           or any(v.get("runner_fault") for v in vectors)  # E141: docker failed under a vector
                           or selfmap.runner_fault(run.get("self_map"))
                           or policyreads.runner_fault(run.get("policy_reads"))
                           or any(m.get("runner_fault") for m in module_less)):
            broken = ["docker"]
        if broken:  # the sandbox itself failed: nothing it printed is evidence about the push
            reasons.append(_reason("infra", ref="kos:" + ",".join(broken)))
            evaluate = False
            outage = True
        else:
            for t in tests:
                if not t["ok"]:
                    reasons.append(_reason("test_failed", ref=t["cmd_sha256"], detail=t.get("output_tail", ""),
                                           test_id=t["id"]))
            for v in vectors:
                if not v["ok"]:
                    reasons.append(_reason("vector_failed", ref=v["id"], detail=v.get("detail", "")))
            licensed = True
            for lic in (run or {}).get("licenses", []):
                if not lic["allowed"]:
                    licensed = False
                    reasons.append(_reason("license_not_allowed",
                                           ref=f"{lic['name']}=={lic['version']}:{lic['expression']}"))
            if not tests:
                reasons.append(_reason("zero_tests"))
            # An own-head request's code asks only for what it finishes; the rest is its exit's (#modulsuz, E630).
            asked = set(meta.get("module_less_code") or []) if meta.get("exit_own_head") else None
            reasons += _module_less_green([m for m in module_less if asked is None or m["mf"] in asked])
            clean = bool(tests) and licensed and all(t["ok"] for t in tests) and all(v["ok"] for v in vectors)
            unrun = set(meta.get("module_less") or []) - {m["mf"] for m in module_less}
            if clean and unrun:  # a green run must carry module-less red for every micro-feature pull named (E05)
                reasons.append(_reason("infra", ref="kos:module_less_incomplete"))
                evaluate = False
                outage = True
            # The brain's own map (`29t`, E585), red or green and at the exit too: a warning in Stage 0, so neither the
            # verdict nor the signed exit moves; a reason the Founder can fix once the lock opened Stage 1. A plan the
            # run does not answer is the referee's gap, never the Founder's (E05).
            plan = meta.get("self_map")
            if selfmap.to_run(plan) is not None and not selfmap.complete(plan, run.get("self_map")):
                reasons.append(_reason("infra", ref="kos:self_map_incomplete"))
                evaluate = False
                outage = True
            elif (found := selfmap.finding(plan, run.get("self_map"))) is not None:
                if table.stage == 0:
                    warnings.append(f"{found[0]}:{selfmap.MAP_PATH}")
                else:
                    reasons.append(_reason(found[0], ref=selfmap.MAP_PATH, detail=found[1]))
            # The loop's policy reads (`29v`, E588), judged at the join: the self map's stage rule, red or green.
            for name, path, detail in (run.get("policy_reads") or {}).get("findings") or []:
                if table.stage:
                    reasons.append(_reason(name, ref=path, detail=detail))
                else:
                    warnings.append(f"{name}:{path}")
        if kind != "exit":
            warnings += [f"vector_group_missing:{g}" for g in groups_missing]

    # Whatever a rival run spent is booked as soon as its record is here, whether or not this run can judge it
    # (E13, K7: with run.json missing the rival is not "expected", and its spend used to vanish). A reused
    # result was booked when it was made.
    if rival is not None and not reuse:
        state["month_spend_usd_micros"] += int(rival.get("cost_usd_micros", 0))
        state["stage_spend_usd_micros"] += int(rival.get("cost_usd_micros", 0))

    rival_valid = False
    rival_side = False  # an evaluated run in which the rival itself failed (E11)
    if rival_expected:
        if rival is None:
            if job_results.get("cagir") == "success":  # a failed job is already reported as infra
                reasons.append(_reason("rival_missing"))
                rival_side = True
                if state["rival_side_streak"] + 1 < RIVAL_SIDE_WARN:
                    evaluate = False  # review this commit again (E166)
                    warnings.append(f"rival_side_retry:{state['rival_side_streak'] + 1}")
        else:
            if rival.get("verdict") in VALID_RIVAL:
                rival_valid = True
            else:
                said = [str(w) for w in rival.get("reasons", [])] or ["unresolved"]
                for why in said:
                    reasons.append(_reason("rival_unresolved", ref=why))
                if any(w.startswith("api_error") for w in said):
                    evaluate = False  # identity, quota, network, timeout or isolation: retry this commit later
                    outage = True
                    stop = next((w.split(":", 1)[1] for w in said if w.startswith("api_error:isolation_")), None)
                elif BUDGET in said:  # the call reached the brake: its spend is booked above; no rival failure (E550)
                    pass
                else:
                    rival_side = not any(counts_against_founder(_reason("rival_unresolved", ref=w)) for w in said)
                    if (rival_side and not any(w.startswith(RIVAL_SIDE_FINAL) for w in said)
                            and state["rival_side_streak"] + 1 < RIVAL_SIDE_WARN):
                        evaluate = False  # review this commit again (E166)
                        warnings.append(f"rival_side_retry:{state['rival_side_streak'] + 1}")
                warnings += [w for w in said if w.startswith("request_rejected")]
    # Reproducers: the rival's own (or the reused rival's) and the state's on code and exit heads (E07, E08).
    attempts = rival.get("attempts", []) if rival_valid else []
    with_repro = {i for i, a in enumerate(attempts) if "reproducer" in a}
    state_expected = list(meta.get("state_repro") or []) if kind in ("code", "exit") and green else []
    state_results = list(state_repro or [])
    complete = True
    if with_repro or state_expected:
        if job_results.get("yeniden") != "success":
            reasons.append(_reason("infra", ref=f"yeniden:{job_results.get('yeniden')}"))
            complete = False
        elif any(r.get("runner_fault") for r in (repro or []) + state_results):  # docker failed: proves nothing
            reasons.append(_reason("infra", ref="yeniden:docker"))
            complete = False
        elif ({r["attempt_index"] for r in repro or []} != with_repro
              or {s["key"] for s in state_results} != set(state_expected)):
            reasons.append(_reason("infra", ref="yeniden:incomplete"))  # a reproducer that never ran (E05)
            complete = False
        if not complete:
            evaluate = False
            outage = True

    refutations = {e["key"]: e for e in state["open_refutations"]}
    claims = state["open_claims"]
    waived = sorted(set(meta.get("waived") or []) & set(refutations))
    for key in waived:  # the operator closed it by hand (`control.json`, `29`)
        refutations.pop(key)
    if complete and not outage:
        reported: set[str] = set()
        # The state's reproducers first: they ran as the state was when `pull` read it.
        for s in state_results:
            if s["source"] == "refutation":
                entry = refutations.get(s["key"])
                # A proven defect still reproduces while its symptom shows because of the code, whatever else the head
                # prints: by the contract the symptom never shows on correct code, and what the reproducer calls
                # correct is no proof the code is (E08; E260 left this rule as it was).
                if entry is not None and s["reproduced"]:
                    entry["last_head"] = head
                    reasons.append(_reason("refutation_still_reproduces", ref=f"repro:{s['key']}", detail=entry["claim"]))
                    reported.add(s["key"])
                continue
            claim = next((c for c in claims if c["id"] == s["key"]), None)
            if claim is not None:
                # A reproducer proves only on the head it was written for (E260). An open claim's did not prove there,
                # so its showing here says only that this head behaves the way it expects: the defect if it expects
                # the symptom, the fix if it expects what correct code prints, which the bytes cannot tell apart. It
                # is recorded for the next rival, which can send it again to be judged on the head it reviews.
                claim["observed"] = _observed(s, head)
        by_index = {r["attempt_index"]: r for r in repro or []}
        for i, attempt in enumerate(attempts):
            result = by_index.get(i)
            # Proof on the head it is judged on: the symptom shows because of the code, and the head does not show what
            # the reproducer itself calls correct (E260); a head that shows both leaves the claim open.
            if result is not None and result["reproduced"] and not result["contradicted"]:
                key = reproducer_key(attempt["reproducer"])
                if key not in reported:
                    reasons.append(_reason("refutation_reproduced", ref=f"repro:{key}", detail=attempt["claim"]))
                    reported.add(key)
                _remember(refutations, key, attempt, head)
                proven = (attempt.get("open_claim"), _claim_id(attempt["claim"]))  # a claim proven is no longer open
                claims[:] = [c for c in claims if c["id"] not in proven]
            elif rival["verdict"] == "refuted":
                _keep_claim(claims, attempt, result, head)

    # A brake stop is neither the Founder's nor the rival's: the head waits for its allowance, unless the run found a
    # reason of the Founder's to reject it anyway (a reproducer): that head is judged for it, as `pull` judges a head
    # with a reason of its own before the brake (E550). An exit request calls no rival, so no brake stops it.
    budget_stop = None
    allowance = meta.get("rival_allowance") or {}
    if any(is_brake_stop(r) for r in reasons):
        warnings.append(f"rival_budget:{allowance.get('brake')}")
        if not any(counts_against_founder(r) for r in reasons):
            evaluate = False
            budget_stop = {"brake": allowance.get("brake"), "allowed_usd_micros": allowance.get("usd_micros")}

    # An own-head request (E630) is a code push first: its exit is judged only once that code has no reason against it,
    # on the head itself, whose rival this run has just reviewed (no reason: a valid rival, its reproducers complete).
    own_head = kind == "code" and bool(meta.get("exit_own_head"))
    exit_block: dict[str, Any] = {"requested": kind == "exit" or own_head, "transferable": False, "missing": []}
    if own_head and reasons:
        exit_block["pinned_sha"] = meta["exit_request"]["sha"] if meta.get("exit_request") else None
        exit_block["not_judged"] = "code_not_accepted"  # the exit is not judged, and the result says so
    elif kind == "exit" or own_head:
        exit_sha = head if own_head else base
        exit_block["pinned_sha"] = (meta.get("exit_request") or {}).get("sha")  # None when malformed (E41)
        missing = exit_block["missing"]
        manifest = meta.get("manifest") or {}
        if list(manifest.get("done_mf", [])) != list(range(1, table.count + 1)):
            missing.append("not_all_micro_features_done")
        missing += [f"vector_group_missing:{g}" for g in groups_missing]  # `asama-0/10` #testler: every group passes
        survived = {a["sha"] for a in state["rival_artifacts"] if a["outcome"] == "survived"}  # E20
        if own_head:  # no reason: this run's rival on the head was valid and complete, recorded below as survived
            survived.add(head)
        others = survived - {exit_sha}
        if exit_sha not in survived:
            missing.append("no_rival_attempt_on_exit_sha")
        if len(others) < rival_min_attempts:
            missing.append(f"rival_attempts:{len(others)}<{rival_min_attempts}")
        if not meta.get("referee_tree_sha256"):
            missing.append("referee_tree_hash")
        # Which exit this is, is the open table's, never the request's (E402): Stage 0's before the lock; past it the
        # open batch's (`26c:17`, `02` 6), the narrow form: its own micro-features (``table`` is the open batch's), the
        # tests, vectors and rival, and the archive's checks of the tree it transfers; the stage's own conditions and
        # the owner's exception of the stage exit are not a batch's (E378).
        stage_exit = not table.stage
        handed = {anchor: meta.get(config.OWNER_EXCEPTIONS[anchor].exception)  # the owner's, from the summary
                  for anchor in OWNER_EXCEPTABLE} if stage_exit else {}
        excepted = frozenset(a for a, exc in handed.items() if _carry_planted(a, exc))  # never without its carry
        checked, detail = _exit_conditions(meta.get("exit_checks"), meta.get("toy_tree_sha256"), excepted,
                                           stage_exit=stage_exit)  # E162
        for anchor, exception in handed.items():  # one exception never takes another's condition off
            if isinstance(exception, dict) and anchor not in excepted:
                ref = NOT_CHECKED + anchor
                detail[ref] = "; ".join(w for w in (CARRY_UNPLANTED[anchor], detail.get(ref)) if w)
        missing += checked
        for m in meta.get("census_missing") or []:  # `29zd` (4), from `pull`: the exit is not transferable
            missing.append(str(m))
            detail[str(m)] = CENSUS_MISSING_DETAIL
        # seed-058 (`29z`): the brain's own contained run on the host, before (B). A red or absent canary keeps the exit
        # closed; it is never an outage, and the run still signs.
        exit_block["canary"] = exitcanary.record(job_results.get("kanarya"), canary)
        for m in exitcanary.missing(exit_block["canary"]):
            missing.append(m)
            detail[m] = exitcanary.DETAIL
        found = [_reason("exit_condition", ref=m, detail=detail.get(m, "")) for m in missing]
        if own_head:  # the request's own reasons and the module-less red the code alone did not ask for, then (A)'s
            asked = set(meta.get("module_less_code") or [])
            exit_block["reasons"] = ([_reason(r) for r in meta.get("exit_pre_reasons") or []]
                                     + _module_less_green([m for m in module_less if m["mf"] not in asked]) + found)
        else:
            reasons += found
        exit_block["checks"] = copy.deepcopy(meta.get("exit_checks") or {})
        if excepted:  # named in every exit result, the transferable one too: an exception, never a pass (`02`)
            # An array by anchor, whatever its length (E563): one shape for every reader of the signed result.
            exit_block["owner_exception"] = [
                {"anchor": anchor, "stage": handed[anchor].get("stage"), "carry_to": handed[anchor].get("carry_to"),
                 "reason": handed[anchor].get("reason"), "carry_commitment": handed[anchor].get("carry_commitment"),
                 "measured": False} for anchor in OWNER_EXCEPTABLE if anchor in excepted]

    accepted = not reasons and kind in ("spec", "code", "exit")
    if kind == "spec":
        verdict = "frozen" if accepted else "rejected"
    elif kind in NOTHING_TO_JUDGE:
        verdict = "noop"
    else:
        verdict = "accepted" if accepted else "rejected"

    if accepted:
        state["last_accepted_sha"] = head
        if kind == "spec":
            state["frozen_specs"].update(meta.get("spec_dir_hashes", {}))
        # A proven defect closes only on an accepted head where it ran to the end and no longer reproduces (E08): a
        # timed-out run showed nothing either way, so it keeps the defect open (E387).
        for s in state_results:
            if s["source"] == "refutation" and not s["reproduced"] and not s.get("timed_out"):
                refutations.pop(s["key"], None)
    # Over the caps the oldest go, each named: a defect or claim the referee stops remembering is never silent (E387).
    kept = list(refutations.values())
    warnings += [f"refutation_evicted:{e['key']}" for e in kept[:-MAX_OPEN_REFUTATIONS]]
    warnings += [f"claim_evicted:{c['id']}" for c in claims[:-MAX_OPEN_CLAIMS]]
    state["open_refutations"] = kept[-MAX_OPEN_REFUTATIONS:]
    state["open_claims"] = claims[-MAX_OPEN_CLAIMS:]

    learning = {"repeated": [], "not_learning": [], "repeat_events": state["repeat_events"]}
    if evaluate and kind not in NOTHING_TO_JUDGE:
        state["last_evaluated_sha"] = head
        learning = _learning(state, reasons, repeat_reject_limit, exam_faults)
    elif evaluate:  # an unchanged tree (an empty commit, a revert): nothing to judge and nothing to learn from
        state["last_evaluated_sha"] = head
    if outage:
        if state["outage_sha"] == head:
            state["outage_count"] += 1
        else:
            state["outage_sha"], state["outage_count"], state["outage_since"] = head, 1, now
        state["outage_stop"] = stop
    elif evaluate and kind not in NOTHING_TO_JUDGE:
        state.update(outage_sha=None, outage_count=0, outage_since=None, outage_stop=None)

    if rival_valid:
        state["rival_side_streak"] = 0
    elif rival_side:  # counted on a retried run too, so the retries end (E166)
        state["rival_side_streak"] += 1
        if state["rival_side_streak"] >= RIVAL_SIDE_WARN:
            warnings.append(f"rival_side_streak:{state['rival_side_streak']}")

    if rival_valid and not complete:  # its reproducers could not run: the retry reuses this verdict (E20)
        state["pending_rival"] = {"sha": head, "rival": copy.deepcopy(rival)}  # with what it cost, booked once
    elif evaluate or (isinstance(pending, dict) and pending.get("sha") != head):
        state["pending_rival"] = None
    if rival_valid and complete and not outage and all(a["sha"] != head for a in state["rival_artifacts"]):
        refuted_here = any(r["kind"] in REFUTATION_KINDS for r in reasons)
        state["rival_artifacts"].append({"sha": head, "outcome": "refuted" if refuted_here else "survived"})

    if meta.get("exit_released"):  # the operator reverted its transfer, or a later stage opened (`cli.exit_pin`)
        state["exit_accepted_sha"] = None
    if accepted and (kind == "exit" or (own_head and not exit_block["reasons"])):
        state["exit_accepted_sha"] = head  # (A): the SHA the import takes; later pushes never move it (E333, E590)
        exit_block["transferable"] = True
        exit_block["referee_tree_sha256"] = meta["referee_tree_sha256"]
        exit_block["toy_tree_sha256"] = meta["toy_tree_sha256"]  # `asama-0/10` #agac; the import's #oyuncak (`10a`)
        exit_block["brain_sha"] = head
        if table.stage:  # the batch the import transfers and writes on its counter row (`26c` stage, batch)
            exit_block["stage"], exit_block["batch"] = table.stage, table.batch
    ahead = meta.get("referee_ahead_of_exit")  # `main`'s referee/ moved past the pinned SHA's (E590, `29u`)
    if ahead:  # a warning, never a reason: the verdict and the streaks are the push's own
        warnings.append(f"referee_ahead_of_exit:{str(ahead)[:7]}")
    if exit_block["requested"]:
        exit_block["repeat_events"] = state["repeat_events"]
        # Listed, never proven here (E260): no rival runs on an exit head, so the operator, who owns the exit's (B) part,
        # reads what each claim's reproducer showed and on which head (`asama-0/10` #rakip).
        exit_block["open_claims"] = [{"id": c["id"], "claim": c["claim"], "first_head": c["first_head"],
                                      "observed": c["observed"]} for c in state["open_claims"]]
        if not exit_block["transferable"] and evaluate and meta.get("exit_request_sha256"):
            # `asama-0/10`, `26c`: the same bytes left in place are ignored in later code pushes (E97), so a request the
            # seed cannot accept yet (E162) never turns every later code push into `exit_request_not_alone`.
            state["rejected_exit_request"] = meta["exit_request_sha256"]
    state["runs"] += 1
    state["origin"] = "artifact"

    rejection = None
    if verdict == "rejected":
        rejection = {"sha": head, "kind": kind, "reasons": reasons}
    # The brain's reports as pull read them (`26c`, E93): each named, its free text dropped when it carries a secret.
    # The open ones warn, never a reason (`26l`, E694): the reading is closed (an unknown or missing state, or a
    # closing state without what it needs, is open); those no operator answer names are the operator's to answer with a
    # seed epoch, those an answer names are the Founder's to confirm, decline or supersede.
    reports = [dict({k: _redacted(r.get(k)) for k in REPORT_FIELDS}, sha256=r.get("sha256"))
               for r in meta.get("reports") or []]
    owed, unconfirmed = reportlife.counts(meta.get("reports") or [], reportlife.load_answers(),
                                          meta.get("reports_unread") or 0)
    if owed:
        warnings.append(f"reports_open:{owed}")
    if unconfirmed:
        warnings.append(f"reports_unconfirmed:{unconfirmed}")
    return {
        "schema": RESULT_SCHEMA,
        "head": head,
        "base": base,
        "kind": kind,
        "verdict": verdict,
        "reasons": reasons,
        "tests": [dict(t, output_tail=_redacted(t.get("output_tail"))) if "output_tail" in t else t for t in tests],
        "vectors": [dict(v, detail=_redacted(v.get("detail"))) if "detail" in v else v for v in vectors],
        "controls": controls,
        # Module-less red, signed with the verdict: each finished MF's tests went red without its module (E169).
        "module_less": module_less,
        "rival": rival,
        "rival_reused": reuse,  # the rival result of an earlier run of this head; its cost was booked then
        "budget_stop": budget_stop,  # the brake that stopped an unjudged head and what that run could spend (E550)
        "reproducers": repro or [],
        "state_reproducers": state_results,
        "exit": exit_block,
        "learning": learning,
        "warnings": warnings,
        "waived": waived,
        "exam_faults": sorted(exam_faults),  # the signatures kept off the streaks this run (`29e` "Sınav hatası")
        # `25`: the summary's, the vectors', the seats' and the policy's hashes this run read, and what was compared to
        # the summary's `drift.hashes` (`cli.operator_hashes`; a mismatch never reaches here, it stopped `pull`)
        "operator_hashes": meta.get("operator_hashes"),
        "licenses": (run or {}).get("licenses", []),
        "state": state,
        "rejection": rejection,
        "reports": reports,
    }
