"""Operator-written inputs, validated strictly. Anything missing or malformed stops the run.

Files, all in the referee repository and written only by the operator (`tohum/25`):
- ``bootstrap.json``: what this bootstrap watches and how it runs.
- ``control.json``: the kill switch, the budget brake and the loop's schedule (`26c`), for this workflow and, through
  the `control` command, for every job of the loop (`29p`); for this workflow also the operator's waivers, reverted
  exits and confirmed exam faults (`29`, `29b`, `29e`).
- ``policy.json``: the constitutional policy (only the keys this bootstrap reads are checked).
- ``setup/summary.json``: the setup summary (seed commit and seed tree hash), the seed epochs delivered since, the
  Stage 0 targets, the honesty commitment and the owner's exceptions to #durustluk and #spec with their commitments
  (`26c`, every key checked).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

SHA_RE = re.compile(r"^[0-9a-f]{40}\Z")
HEX64_RE = re.compile(r"^[0-9a-f]{64}\Z")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}\Z")
IMAGE_RE = re.compile(r"^[a-z0-9./_-]+(?::[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}\Z")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}\Z")


class ConfigError(ValueError):
    """An operator file is missing, malformed, or says stop."""


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"missing {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}") from exc


def _req(obj: Any, key: str, kind: type, where: str) -> Any:
    if not isinstance(obj, dict) or key not in obj:
        raise ConfigError(f"{where}: missing key {key!r}")
    value = obj[key]
    if kind is int and isinstance(value, bool):
        raise ConfigError(f"{where}.{key} must be an integer")
    if not isinstance(value, kind):
        raise ConfigError(f"{where}.{key} must be {kind.__name__}")
    return value


def _pos_int(obj: Any, key: str, where: str) -> int:
    value = _req(obj, key, int, where)
    if value <= 0:
        raise ConfigError(f"{where}.{key} must be positive")
    return value


@dataclass(frozen=True)
class RivalConfig:
    model: str
    effort: str
    max_turns: int
    per_run_cap_usd_micros: int


@dataclass(frozen=True)
class Limits:
    test_timeout_s: int
    reproducer_timeout_s: int
    max_prompt_chars: int
    max_tree_bytes: int


@dataclass(frozen=True)
class Bootstrap:
    brain_repo: str
    brain_branch: str
    image: str
    rival: RivalConfig
    limits: Limits


MODEL_RE = re.compile(r"^claude-[a-z0-9][a-z0-9.-]*\Z")
REMOVED_KEYS = {"max_tokens": "the rival runs through the claude CLI, which takes no per-request token limit flag",
                "price_micros_per_mtok": "cost is the CLI's own list-price estimate"}


def _only_known(obj: dict[str, Any], known: set[str], where: str) -> None:
    unknown = sorted(set(obj) - known)
    if unknown:
        hints = "; ".join(f"{k} was removed: {REMOVED_KEYS[k]}" for k in unknown if k in REMOVED_KEYS)
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}" + (f" ({hints})" if hints else ""))


def load_bootstrap(root: Path) -> Bootstrap:
    data = _load(root / "bootstrap.json")
    where = "bootstrap.json"
    if isinstance(data, dict):
        _only_known(data, {"brain_repo", "brain_branch", "image", "rival", "limits"}, where)
    repo = _req(data, "brain_repo", str, where)
    if not REPO_RE.match(repo):
        raise ConfigError(f"{where}.brain_repo must be owner/name")
    branch = _req(data, "brain_branch", str, where)
    if not BRANCH_RE.match(branch) or ".." in branch:
        raise ConfigError(f"{where}.brain_branch is not a plain branch name")
    image = _req(data, "image", str, where)
    if not IMAGE_RE.match(image):
        raise ConfigError(f"{where}.image must be pinned by digest (name@sha256:<64 hex>)")
    rival = _req(data, "rival", dict, where)
    rw = f"{where}.rival"
    _only_known(rival, {"model", "effort", "max_turns", "per_run_cap_usd_micros"}, rw)
    model = _req(rival, "model", str, rw)
    if not MODEL_RE.match(model):
        raise ConfigError(f"{rw}.model must be a full model id such as claude-sonnet-5-5 (the served model is "
                          "compared with it)")
    effort = _req(rival, "effort", str, rw)
    if effort not in {"low", "medium", "high", "xhigh", "max"}:
        raise ConfigError(f"{rw}.effort is not a known effort level")
    limits = _req(data, "limits", dict, where)
    lw = f"{where}.limits"
    _only_known(limits, {"test_timeout_s", "reproducer_timeout_s", "max_prompt_chars", "max_tree_bytes"}, lw)
    return Bootstrap(
        brain_repo=repo,
        brain_branch=branch,
        image=image,
        rival=RivalConfig(
            model=model,
            effort=effort,
            max_turns=_pos_int(rival, "max_turns", rw),
            per_run_cap_usd_micros=_pos_int(rival, "per_run_cap_usd_micros", rw),
        ),
        limits=Limits(
            test_timeout_s=_pos_int(limits, "test_timeout_s", lw),
            reproducer_timeout_s=_pos_int(limits, "reproducer_timeout_s", lw),
            max_prompt_chars=_pos_int(limits, "max_prompt_chars", lw),
            max_tree_bytes=_pos_int(limits, "max_tree_bytes", lw),
        ),
    )


def control_state(path: Path) -> dict[str, Any]:
    """``control.json``, failing closed (`26c`): it stops unless the kill switch is explicitly off and the budget state
    is ok."""
    data = _load(path)
    if not isinstance(data, dict) or data.get("kill_switch") is not False:
        raise ConfigError("control.json: kill switch is on or not explicitly false")
    if data.get("budget_state") != "ok":
        raise ConfigError("control.json: budget_state is not 'ok'")
    return data


def check_control(root: Path) -> None:
    """Fail closed unless the kill switch is explicitly off and the budget state is ok."""
    control_state(root / "control.json")


LOOP_EVENTS = ("schedule", "workflow_dispatch")  # the loop's triggers (`asama-0/01` D0, `25a`)


def loop_goes(path: Path, event: str) -> bool:
    """D0 of a loop job (`asama-0/01`, `29p`): whether it goes on. Stops (ConfigError) on the kill switch or the budget
    brake, and on a trigger the loop never runs on; a scheduled run is paused (False) unless ``loop_schedule`` is
    exactly true (`26c`: missing is false); the operator's dispatch goes."""
    data = control_state(path)
    if event not in LOOP_EVENTS:
        raise ConfigError(f"the loop runs on {' or '.join(LOOP_EVENTS)}, not on {event!r}")
    return event == "workflow_dispatch" or data.get("loop_schedule") is True


WAIVER_RE = re.compile(r"^[0-9a-f]{16}\Z")


def load_waivers(root: Path) -> list[str]:
    """Proven defects the operator closed by hand: ``control.json`` ``waived_refutations``, a list of the
    16-character reproducer keys a rejection names as ``repro:<key>`` (`tohum/29`, E08). Optional."""
    data = _load(root / "control.json")
    waived = data.get("waived_refutations", []) if isinstance(data, dict) else []
    if not isinstance(waived, list) or not all(isinstance(w, str) and WAIVER_RE.match(w) for w in waived):
        raise ConfigError("control.json.waived_refutations must be a list of 16-character reproducer keys")
    return sorted(set(waived))


@dataclass(frozen=True)
class ExamFault:
    """A rejection the operator confirmed was the exam's own fault (`29e` "Sınav hatası", E53, E426): the head it
    rejected and the signature it was counted under (`decide.signature`, the state's ``reject_streaks`` key)."""
    head: str
    signature: str


EXAM_FAULT_KEYS = frozenset({"head", "signature"})
SIGNATURE_RE = re.compile(r"^[a-z_]+:[^\r\n]{0,500}\Z")  # `<kind>:<test_id or ref>`; `zero_tests:` names none


def load_exam_faults(root: Path) -> list[ExamFault]:
    """``control.json`` ``exam_faults``: ``[{head, signature}]``, optional (missing is none). The operator's file, so
    anything malformed stops the run instead of turning into the Founder's rejection."""
    data = _load(root / "control.json")
    rows = data.get("exam_faults", []) if isinstance(data, dict) else []
    if not isinstance(rows, list):
        raise ConfigError("control.json.exam_faults must be a list of {head, signature}")
    faults = []
    for i, row in enumerate(rows):
        where = f"control.json.exam_faults[{i}]"
        if not isinstance(row, dict) or set(row) != EXAM_FAULT_KEYS:
            raise ConfigError(f"{where} must have exactly the keys head, signature (`26c`, `29e`)")
        if not isinstance(row["head"], str) or not SHA_RE.match(row["head"]):
            raise ConfigError(f"{where}.head must be the 40-character SHA of the rejected head")
        if not isinstance(row["signature"], str) or not SIGNATURE_RE.match(row["signature"]):
            raise ConfigError(f"{where}.signature must be a rejection signature, <kind>:<test or ref> (`29b`)")
        faults.append(ExamFault(row["head"], row["signature"]))
    return faults


def load_reverted_exits(root: Path) -> list[str]:
    """Accepted exits whose transfer the operator reverted after a red (B): ``control.json`` ``reverted_exits``, a list
    of the brain heads the signed results named (`asama-0/10a` and `25a` "Başarısızlık", E333). Optional: missing is
    none, so the freeze after (A) holds; anything else than a list of 40-character SHAs stops the run."""
    data = _load(root / "control.json")
    reverted = data.get("reverted_exits", []) if isinstance(data, dict) else []
    if not isinstance(reverted, list) or not all(isinstance(s, str) and SHA_RE.match(s) for s in reverted):
        raise ConfigError("control.json.reverted_exits must be a list of 40-character commit SHAs")
    return sorted(set(reverted))


SPDX_ID_RE = re.compile(r"^[A-Za-z0-9.+-]{1,64}\Z")
PIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]*==[A-Za-z0-9.+!-]+\Z")


STAGE_BUDGET_RE = re.compile(r"^asama_(0|[1-9][0-9]?)\Z")  # `stage_budgets.asama_<k>` (`18a`)


@dataclass(frozen=True)
class Policy:
    monthly_cap_usd_micros: int
    stage_rival_usd_micros: dict[int, int]  # stage -> `stage_budgets.asama_<k>.rival_usd`, the stages that name one
    rival_min_attempts: int
    repeat_reject_limit: int
    license_allowlist: frozenset[str]
    license_exceptions: dict[str, str]

    def rival_usd_micros(self, stage: int) -> int:
        """The open stage's rival brake (`29b`, `26e`, E492): ``stage_budgets.asama_<stage>.rival_usd``. Stage 0's must
        be there whenever the file loads; a later stage's is read only once its lock is open, so a policy without it
        stops that stage's runs (`26c`: an operator file fails closed) and `stage-open` opens no lock on it."""
        if stage not in self.stage_rival_usd_micros:
            raise ConfigError(f"policy.json.constitutional.stage_budgets.asama_{stage}.rival_usd is missing: the open "
                              "stage's rival brake (`29b`, `26e`)")
        return self.stage_rival_usd_micros[stage]


def _stage_rival_budgets(budgets: dict[str, Any], where: str) -> dict[int, int]:
    """Every ``asama_<k>.rival_usd`` the operator wrote, in micro-USD; Stage 0's is required (`asama-0/12`). A later
    stage's block may name other keys only (`asama-1/10` lists the Founder's too); a ``rival_usd`` that is there must be
    a positive whole number of USD, whichever stage is open, as a malformed operator value stops the run."""
    _req(budgets, "asama_0", dict, where)
    found: dict[int, int] = {}
    for key, block in budgets.items():
        match = STAGE_BUDGET_RE.match(key)
        if match and isinstance(block, dict) and (key == "asama_0" or "rival_usd" in block):
            found[int(match.group(1))] = _pos_int(block, "rival_usd", f"{where}.{key}") * 1_000_000
    return found


def load_policy(root: Path) -> Policy:
    return policy_of(_load(root / "policy.json"))


def policy_of(data: Any) -> Policy:
    """`policy.json`'s content, parsed (`load_policy` reads it from a checkout, `stage-open` from a commit)."""
    const = _req(data, "constitutional", dict, "policy.json")
    cw = "policy.json.constitutional"
    params = _req(const, "stage_params", dict, cw)
    budgets = _req(const, "stage_budgets", dict, cw)
    rival_budgets = _stage_rival_budgets(budgets, f"{cw}.stage_budgets")
    allow = _req(const, "license_allowlist", list, cw)
    if not allow or not all(isinstance(a, str) and SPDX_ID_RE.match(a) for a in allow):
        raise ConfigError(f"{cw}.license_allowlist must be a non-empty list of SPDX identifiers")
    exceptions = _req(const, "license_exceptions", dict, cw)
    for pin, entry in exceptions.items():
        if not PIN_RE.match(pin) or not isinstance(entry, dict) or set(entry) != {"expression", "evidence"} \
                or not all(isinstance(v, str) and v.strip() for v in entry.values()):
            raise ConfigError(f"{cw}.license_exceptions[{pin!r}] must be "
                              "{{expression, evidence}} keyed by normalised name==version")
    return Policy(
        monthly_cap_usd_micros=_pos_int(const, "monthly_cap_usd", cw) * 1_000_000,
        stage_rival_usd_micros=rival_budgets,
        rival_min_attempts=_pos_int(params, "rival_min_attempts", f"{cw}.stage_params"),
        repeat_reject_limit=_pos_int(params, "repeat_reject_limit", f"{cw}.stage_params"),
        license_allowlist=frozenset(allow),
        license_exceptions={pin: entry["expression"] for pin, entry in exceptions.items()},
    )


@dataclass(frozen=True)
class SeedEpoch:
    """A seed the operator delivered into the brain (`25` 10b, `26c` ``seed_epochs[]``): the brain commit that carries
    it and the tree hashes of its ``spec/tohum/`` and ``seed/`` there (``seed_sha256`` is None when the brain has no
    ``seed/``). ``bootstrap_sha256`` is the referee's ``bootstrap/`` copy of the same seed."""
    commit: str
    spec_tohum_sha256: str
    seed_sha256: str | None
    bootstrap_sha256: str


@dataclass(frozen=True)
class CensusRule:
    """One rule of a target's census set (`29zd` (1)): the tool's own rule id and the units it is enabled in, or
    None when the set carries no units (the toy's)."""
    rule_id: str
    units: tuple[str, ...] | None


@dataclass(frozen=True)
class Census:
    """A target's census set, ``targets[].census`` (`29zd` (1)): operator data written from the seed vector group
    ``vector`` names (`29zd` (2)); the bootstrap referee holds it equal to that group at every judged pull (`cli`)."""
    tool: str
    vector: str
    rules: tuple[CensusRule, ...]


@dataclass(frozen=True)
class Target:
    """A Stage 0 target (`25` 10a, `26c` ``targets[]``). ``identifiers`` are the names the generality check looks for
    in `referee/` (`asama-0/10` #genellik); ``base_sha`` is None for a target with no commit yet (the toy is empty
    until the exit's import, `25` 10)."""
    id: str
    repo: str
    kind: str
    base_sha: str | None
    identifiers: tuple[str, ...]
    excluded_paths: tuple[str, ...]
    unit_candidates: tuple[str, ...]
    safety_paths: tuple[str, ...] = ()  # the owner's physical safety paths, when the row names them (`05`, `26c`)
    census: Census | None = None  # the target's census set, when the row names one (`29zd`)


@dataclass(frozen=True)
class TreeHashes:
    """`01c`'s ``drift.hashes`` as far as this referee reads them: the tree hashes of the referee repository's `vectors/`
    and `seats/` (the hash of `25a` 1's referee code recipe). `25`: the bootstrap referee stops when its own hashes of
    the two differ from the summary's."""
    vectors_sha256: str
    seats_sha256: str


@dataclass(frozen=True)
class OwnerException:
    """The owner's named exception to one of Stage 0's exit conditions (`02` "Sahip istisnası", `26c`): the condition
    can be neither measured nor passed there, so Stage 0's exit names it and Stage 1's (A) must measure it, with no
    second exception. One anchor, one stage, one carry target. #durustluk's plant was not made before the Founder
    started (`25` 10c; E287, E294); #spec's mechanical check has no machine definition (E286, E561). The commitment
    beside it is what Stage 1 measures; without the right one the exception takes nothing off the exit (`decide`,
    E297, E562): Stage 1 could not be held to it either."""
    stage: int
    carry_to: int
    reason: str


@dataclass(frozen=True)
class Exceptable:
    """An exit condition the owner may except, by its two `setup/summary.json` fields (`26c`). ``seed_record``: the
    carry is the seed's own record `stages/carry-<anchor>.json` and the commitment is its sha256 (`stages`), so a
    commitment without the exception commits to nothing and is refused; otherwise the commitment is the operator's
    plant and stands alone (`25` 10c)."""
    exception: str
    commitment: str
    seed_record: bool


# The one table of the owner's exceptions (`02` "Sahip istisnası"), sorted by anchor: the order the signed result
# names them in (E563). The field names are the `Summary` attributes and the keys pull hands `decide`.
OWNER_EXCEPTIONS = {"durustluk": Exceptable("honesty_exception", "honesty_commitment", seed_record=False),
                    "spec": Exceptable("spec_exception", "spec_commitment", seed_record=True)}


@dataclass(frozen=True)
class Summary:
    seed_commit: str
    seed_tree_sha256: str
    epochs: tuple[SeedEpoch, ...] = ()
    targets: tuple[Target, ...] | None = None  # None: the summary has no targets[] yet (E99, E284)
    honesty_commitment: str | None = None  # sha256(canonical(key)) of the plant (`25` 10c)
    honesty_exception: OwnerException | None = None  # with a commitment beside it, the plant is the carried stage's
    spec_commitment: str | None = None  # sha256(canonical(record)) of the seed's `stages/carry-spec.json` (E562)
    spec_exception: OwnerException | None = None  # takes #spec off only beside that record's hash (`decide`)
    drift_hashes: TreeHashes | None = None  # `drift.hashes` (`01c`); None in a summary written before `drift` (`25`)

    @property
    def epoch(self) -> SeedEpoch | None:
        """The last seed epoch, the one the brain's seed must equal; None while only the setup seed exists."""
        return self.epochs[-1] if self.epochs else None

    def owner_exceptions(self) -> Iterator[tuple[str, OwnerException, str | None]]:
        """The owner's exceptions the summary names, as (anchor, exception, the commitment beside it), by anchor."""
        for anchor, fields in OWNER_EXCEPTIONS.items():
            exception = getattr(self, fields.exception)
            if exception is not None:
                yield anchor, exception, getattr(self, fields.commitment)


EPOCH_KEYS = frozenset({"commit", "spec_tohum_sha256", "seed_sha256", "bootstrap_sha256"})
TARGET_KEYS = frozenset({"id", "repo", "kind", "base_sha", "identifiers", "excluded_paths", "unit_candidates"})
# The owner's optional physical safety paths (`05` "Fiziksel güvenlik", E421): they only widen what the brain's
# `profile.derive` derives, so this referee checks their form and nothing else reads them here. The target's census
# set (`29zd`, seed-113): its form here, its equality to the seed's vector group at every judged pull (`cli`).
TARGET_OPTIONAL_KEYS = frozenset({"safety_paths", "census"})
CENSUS_KEYS = frozenset({"tool", "vector", "rules"})  # `29zd` (1): exactly these keys
CENSUS_RULE_KEYS = frozenset({"rule_id"})  # and `units`, on every rule or on none
TARGET_KINDS = ("toy", "copy")
OWNER_EXCEPTION_KEYS = frozenset({"stage", "carry_to", "reason"})


def names_the_copy(targets: tuple[Target, ...] | None) -> bool:
    """Whether ``targets[]`` names a copy target and every copy target's identifiers (`25` 10a): the names #genellik
    looks for (`asama-0/10`, E284), so what Stage 0 needs before it starts (E293). The toy's content is the Founder's
    own fixture, so a toy target needs none."""
    copies = [t for t in targets or () if t.kind == "copy"]
    return bool(copies) and all(t.identifiers for t in copies)


def _texts(row: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = row[key]
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ConfigError(f"{where}.{key} must be a list of non-empty strings")
    return tuple(value)


def _census(value: Any, units: tuple[str, ...], where: str) -> Census:
    """``targets[].census``, read strictly (`29zd` (1), (5)): ``{tool, vector, rules: [{rule_id, units?}]}`` with
    exactly these keys; one tool, a non-empty vector name, at least one rule, no rule id twice; ``units`` on every rule
    or on none, each a non-empty list of distinct units of the target's own ``unit_candidates`` (`26c:33`). Anything
    else is `census_invalid` and, the summary being the operator's, stops the run. No message names a rule id (`29e`):
    a rule is named by its index."""
    def invalid(why: str) -> ConfigError:
        return ConfigError(f"census_invalid: {where}.census {why} (`29zd`)")

    if not isinstance(value, dict) or set(value) != CENSUS_KEYS:
        raise invalid(f"must have exactly the keys {', '.join(sorted(CENSUS_KEYS))}")
    for key in ("tool", "vector"):
        if not isinstance(value[key], str) or not value[key].strip():
            raise invalid(f"{key} must be a non-empty string (one tool, one vector group)")
    rows = value["rules"]
    if not isinstance(rows, list) or not rows:
        raise invalid("rules must be a non-empty list")
    rules: list[CensusRule] = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not CENSUS_RULE_KEYS <= set(row) <= CENSUS_RULE_KEYS | {"units"}:
            raise invalid(f"rules[{i}] must have the key rule_id, and optionally units")
        if not isinstance(row["rule_id"], str) or not row["rule_id"].strip():
            raise invalid(f"rules[{i}].rule_id must be a non-empty string")
        found = row.get("units")
        if "units" in row and not (isinstance(found, list) and found and len(set(found)) == len(found)
                                   and all(isinstance(u, str) and u in units for u in found)):
            raise invalid(f"rules[{i}].units must be a non-empty list of distinct units of the target's "
                          "unit_candidates")
        rules.append(CensusRule(row["rule_id"], tuple(found) if "units" in row else None))
    if len({r.rule_id for r in rules}) != len(rules):
        raise invalid("holds a rule twice")
    if len({r.units is None for r in rules}) != 1:
        raise invalid("carries units on some rules only")
    return Census(value["tool"], value["vector"], tuple(rules))


def target(row: Any, where: str) -> Target:
    """One ``targets[]`` row, read strictly: exactly `26c`'s keys, so a misspelt key stops the run instead of leaving a
    list unread (`26c`: a missing or unknown field fails closed). ``safety_paths`` may be left out; when present it is
    a list of non-empty strings like the other lists. ``census`` may be left out (`29zd`); when present its form is
    `_census`'s."""
    if not isinstance(row, dict) or not TARGET_KEYS <= set(row) <= TARGET_KEYS | TARGET_OPTIONAL_KEYS:
        raise ConfigError(f"{where} must have exactly the keys {', '.join(sorted(TARGET_KEYS))}, and optionally "
                          f"{', '.join(sorted(TARGET_OPTIONAL_KEYS))} (`26c`)")
    safety = _texts(row, "safety_paths", where) if "safety_paths" in row else ()
    if not isinstance(row["id"], str) or not row["id"].strip():
        raise ConfigError(f"{where}.id must be a non-empty string")
    if not isinstance(row["repo"], str) or not REPO_RE.match(row["repo"]):
        raise ConfigError(f"{where}.repo must be owner/name")
    if row["kind"] not in TARGET_KINDS:
        raise ConfigError(f"{where}.kind must be one of {', '.join(TARGET_KINDS)}")
    if row["base_sha"] is not None and not (isinstance(row["base_sha"], str) and SHA_RE.match(row["base_sha"])):
        raise ConfigError(f"{where}.base_sha must be a 40-character commit SHA, or null for a target with no commit")
    lists = [_texts(row, key, where) for key in ("identifiers", "excluded_paths", "unit_candidates")]
    census = _census(row["census"], lists[2], where) if "census" in row else None
    return Target(row["id"], row["repo"], row["kind"], row["base_sha"], *lists, safety, census)


def _epoch(row: Any, where: str) -> SeedEpoch:
    if not isinstance(row, dict) or set(row) != EPOCH_KEYS:
        raise ConfigError(f"{where} must have exactly the keys {', '.join(sorted(EPOCH_KEYS))} (`26c`)")
    if not isinstance(row["commit"], str) or not SHA_RE.match(row["commit"]):
        raise ConfigError(f"{where}.commit must be a 40-character commit SHA")
    for key in ("spec_tohum_sha256", "bootstrap_sha256"):
        if not isinstance(row[key], str) or not HEX64_RE.match(row[key]):
            raise ConfigError(f"{where}.{key} must be 64 hex characters")
    if row["seed_sha256"] is not None and not (isinstance(row["seed_sha256"], str) and HEX64_RE.match(row["seed_sha256"])):
        raise ConfigError(f"{where}.seed_sha256 must be 64 hex characters, or null when the brain has no seed/")
    return SeedEpoch(row["commit"], row["spec_tohum_sha256"], row["seed_sha256"], row["bootstrap_sha256"])


def load_summary(root: Path) -> Summary:
    return summary_of(_load(root / "setup" / "summary.json"))


def summary_of(data: Any) -> Summary:
    """`setup/summary.json`'s content, parsed (`load_summary` reads it from a checkout, `stage-open` from a commit)."""
    where = "setup/summary.json"
    seed_commit = _req(data, "seed_commit", str, where)
    if not SHA_RE.match(seed_commit):
        raise ConfigError(f"{where}.seed_commit must be a 40-character commit SHA")
    seed_tree = _req(data, "seed_tree_sha256", str, where)
    if not HEX64_RE.match(seed_tree):
        raise ConfigError(f"{where}.seed_tree_sha256 must be 64 hex characters")
    epochs: tuple[SeedEpoch, ...] = ()
    if "seed_epochs" in data:  # absent: no seed was delivered after setup
        rows = data["seed_epochs"]
        if not isinstance(rows, list) or not rows:
            raise ConfigError(f"{where}.seed_epochs must be a non-empty list of seed epochs")
        epochs = tuple(_epoch(row, f"{where}.seed_epochs[{i}]") for i, row in enumerate(rows))
    targets: tuple[Target, ...] | None = None
    if "targets" in data:  # absent: the operator has not named the targets yet (`25` 10a)
        if not isinstance(data["targets"], list):
            raise ConfigError(f"{where}.targets must be a list of targets")
        targets = tuple(target(row, f"{where}.targets[{i}]") for i, row in enumerate(data["targets"]))
        if len({t.id for t in targets}) != len(targets):
            raise ConfigError(f"{where}.targets: two targets have the same id")
    owned: dict[str, Any] = {}
    for anchor, fields in OWNER_EXCEPTIONS.items():  # `02` "Sahip istisnası": one table, one reading (E561)
        if fields.commitment in data:  # a sha256: the honesty key itself is never in open text (`25` 10c)
            commitment = data[fields.commitment]
            if not isinstance(commitment, str) or not HEX64_RE.match(commitment):
                raise ConfigError(f"{where}.{fields.commitment} must be 64 lower-case hex characters")
            owned[fields.commitment] = commitment
        if fields.exception in data:  # beside it, the commitment is what the carried stage measures
            owned[fields.exception] = _owner_exception(data[fields.exception], f"{where}.{fields.exception}")
        elif fields.seed_record and fields.commitment in owned:
            raise ConfigError(f"{where}.{fields.commitment} without {fields.exception}: it commits to the seed's carry "
                              f"record of #{anchor}, which only the owner's exception carries (`02`)")
    return Summary(seed_commit=seed_commit, seed_tree_sha256=seed_tree, epochs=epochs, targets=targets,
                   drift_hashes=drift_hashes(data, where), **owned)


DRIFT_HASH_KEYS = ("vectors_sha256", "seats_sha256")  # the two `25` stops on; `01c`'s third is the loop's to compare


def drift_hashes(data: dict[str, Any], where: str) -> TreeHashes | None:
    """The reference the bootstrap referee compares its own `vectors/` and `seats/` hashes to (`25`): the summary's
    `drift.hashes` (`01c`), the one place the operator writes them, never a second copy. A summary without `drift` was
    written before `01c`'s baseline and stays usable here: the signed result names its hashes as not compared (`drift`
    is `drift.check`'s input, and that is the loop's to refuse, `01c`). A `drift` whose `hashes` lacks either value, or
    holds one that is not 64 lower-case hex characters, stops the run: half a baseline would compare nothing unseen."""
    if "drift" not in data:
        return None
    drift = data["drift"]
    hashes = drift.get("hashes") if isinstance(drift, dict) else None
    if not isinstance(hashes, dict):
        raise ConfigError(f"{where}.drift must be an object with a hashes object (`01c`)")
    for key in DRIFT_HASH_KEYS:
        if not isinstance(hashes.get(key), str) or not HEX64_RE.match(hashes[key]):
            raise ConfigError(f"{where}.drift.hashes.{key} must be 64 lower-case hex characters (`01c`)")
    return TreeHashes(hashes["vectors_sha256"], hashes["seats_sha256"])


def _owner_exception(row: Any, where: str) -> OwnerException:
    """An owner's exception, read strictly: exactly `26c`'s keys; the condition is Stage 0's (`asama-0/10`), so the
    exception is Stage 0's and carries to Stage 1; the reason names why (the register row) in a non-empty text."""
    if not isinstance(row, dict) or set(row) != OWNER_EXCEPTION_KEYS:
        raise ConfigError(f"{where} must have exactly the keys {', '.join(sorted(OWNER_EXCEPTION_KEYS))} (`26c`)")
    if type(row["stage"]) is not int or row["stage"] != 0:
        raise ConfigError(f"{where}.stage must be 0: the excepted condition is Stage 0's (`asama-0/10`)")
    if type(row["carry_to"]) is not int or row["carry_to"] != row["stage"] + 1:
        raise ConfigError(f"{where}.carry_to must be {row['stage'] + 1}: the next stage measures it (`02`)")
    if not isinstance(row["reason"], str) or not row["reason"].strip():
        raise ConfigError(f"{where}.reason must name why the condition cannot be measured (a non-empty text)")
    return OwnerException(row["stage"], row["carry_to"], row["reason"])


def start_missing(summary: Summary) -> list[str]:
    """What the setup summary lacks for Stage 0 to start (`25` 10a, 10c and "Aşama 0 bu özet olmadan başlamaz"; E293):
    the referee builds no first state without it, so a setup item cannot be skipped unseen again. The honesty
    commitment is needed with or without the owner's exception (E297): beside the exception it is the plant of the
    stage the exception carries to, so no pilot starts, or restarts from a lost state, with the rehearsal unplanted."""
    missing = []
    if not names_the_copy(summary.targets):
        missing.append("targets[] naming the copy target's identifiers (`25` 10a)")
    if summary.honesty_commitment is None:
        missing.append("honesty_commitment (`25` 10c; beside the owner's honesty_exception, the carried stage's plant, "
                       "`02`)")
    return missing
