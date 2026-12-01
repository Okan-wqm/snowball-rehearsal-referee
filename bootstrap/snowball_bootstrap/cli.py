"""Command-line entry points: one subcommand per workflow step (`workflow/bootstrap.yml`)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import (canon, config, drillfixtures, exitcanary, exitchecks, ghapi, gitio, ledgercheck, licenses, parts,
               policyreads, reportlife, selfmap, stagelock, stages, state as st, wiring)
from .classify import (LEDGER_FILE, REPORTS_DIR, SEED_DIRS, classify, is_founder_record, is_seed_path,
                       spec_stage_dirs)
from .container import DockerRunner
from .decide import OUTAGE_GIVE_UP_DAYS, OUTAGE_RETRY_LIMIT, decide, utc_now
from .importer import ImportErrorStop, run_import, verify_signature
from .manifest import ManifestError, check_stage, declares, parse_lockfile, parse_manifest
from .moduleless import run_module_less, units
from .parts import PartError
from .reproduce import run_reproducers, run_state_reproducers
from .rival import (HIDDEN_DIRS, HIDDEN_NAMES, RivalOutcome, build_context, extract_seat_prompt, hidden, resolve_claude,
                    run_rival)
from .treehash import path_problem, TreeError, dir_hash, extract, is_utf8_name, iter_files, shown, tree_hash
from .vectors import applied, call_inputs, fixtures, missing_groups

EXIT_FILE = "exit-request.json"
MANIFEST_FILE = "snowball-tests.json"
STATE_ARTIFACT = "bootstrap-state"
SEATS_FILE = "29-tohum-koltuklari.md"
PIP_PLATFORMS = ("manylinux_2_39_x86_64", "manylinux_2_34_x86_64", "manylinux_2_28_x86_64",
                 "manylinux_2_17_x86_64", "manylinux2014_x86_64", "any")
SPEC_PAGES = ("00-", "00a-", "02-", "03-")
CODE_PAGES = ("00-", "00a-", "04-", "04a-", "08-", "26e-", "26h-", "29a-", "29b-", "29c-")  # and the open stage's
# (`stages.STAGE_PAGES`); 26e and 26h are the batch tables' pages, which prevail over the stage pages (`02`, epoch Z)


# ---------------------------------------------------------------- helpers

def output(**values: Any) -> None:
    """Write step outputs for GitHub Actions and echo them."""
    path = os.environ.get("GITHUB_OUTPUT")
    lines = [f"{k}={str(v).lower() if isinstance(v, bool) else v}" for k, v in values.items()]
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def summary(markdown: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(markdown + "\n")


def month_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canon.dump(value), encoding="utf-8")


def pack_dir(src: Path, out: Path) -> str:
    """Deterministic tar of a directory; returns its sha256."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(p for p in src.rglob("*") if p.is_file() and not p.is_symlink()):
            data = path.read_bytes()
            info = tarfile.TarInfo(path.relative_to(src).as_posix())
            info.size, info.mtime, info.mode = len(data), 0, 0o644
            tar.addfile(info, io.BytesIO(data))
    out.write_bytes(buf.getvalue())
    return hashlib.sha256(buf.getvalue()).hexdigest()


def unpack(tar_path: Path, expected_sha: str, dest: Path) -> None:
    data = tar_path.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha:
        raise SystemExit(f"artifact hash mismatch: {actual} != {expected_sha}")
    extract(data, dest, max_bytes=2_000_000_000)


def tar_file(tar_bytes: bytes, wanted: str) -> bytes | None:
    for path, content, _exec in iter_files(tar_bytes):
        if path.as_posix() == wanted:
            return content
    return None


def tar_page(tar_bytes: bytes, prefix: str) -> tuple[str, str] | None:
    for path, content, _exec in iter_files(tar_bytes):
        name = path.as_posix()
        if name.startswith(prefix) and name.endswith(".md"):
            return name, content.decode("utf-8", "replace")
    return None


def brakes_left(policy: config.Policy, prev: dict[str, Any], stage: int) -> dict[str, int]:
    """What is left of the month's cap and of the open stage's brake (`29b`, `26e`, E492), the stage's spend counted
    from its lock (``prev`` is `state.for_stage`'s)."""
    return {"month": policy.monthly_cap_usd_micros - prev["month_spend_usd_micros"],
            "stage": policy.rival_usd_micros(stage) - prev["stage_spend_usd_micros"]}


def rival_allowance(policy: config.Policy, per_run_cap: int, prev: dict[str, Any], stage: int) -> tuple[int, str]:
    """What one rival run may spend and the brake that sets it, ``month``, ``stage`` or ``per_run`` (`29e` "Bütçe
    durması", E550): `brakes_left` and the per-run cap (`bootstrap.json` `rival.per_run_cap_usd_micros`, the CLI's
    `--max-budget-usd`). A tie is named in that order. `pull`, `rival` and `poll` read it here; `rival.run_rival`
    clamps to the same per-run cap again as the CLI's own guard, never to another value."""
    left = dict(brakes_left(policy, prev, stage), per_run=per_run_cap)
    brake = min(left, key=lambda name: left[name])
    return left[brake], brake


def brake_raised(root: Path, boot: config.Bootstrap, prev: Any, stop: Any) -> bool:
    """Whether a head a brake stopped (the newest result's ``budget_stop``) may be judged now: one run may spend more
    on it than the stopped run could (at least nothing), so the same head is judged by itself when the month turns or
    the operator raises a brake (`29e` "Bütçe durması", `asama-0/12`, E34, E550), and never again before. What cannot
    be read here is True: `pull` reads the operator's files and the state verified and stops visibly on them."""
    try:
        stage = stagelock.open_table(root).stage
        state = st.for_stage(st.rollover(prev, month_now()), stage)
        now, _brake = rival_allowance(config.load_policy(root), boot.rival.per_run_cap_usd_micros, state, stage)
        had = stop.get("allowed_usd_micros")
        had = had if isinstance(had, int) and not isinstance(had, bool) else 0
        return now > max(had, 0)
    except Exception as exc:  # the poll only spares a run here: when it cannot read, judge as before
        print(f"::warning::poll could not read the rival brake: {type(exc).__name__}")
        return True


# ---------------------------------------------------------------- commands

LOOP_FLAGS = ("control", "job", "event", "github_output")


def cmd_control(args: argparse.Namespace) -> int:
    """The kill switch, read live. With ``--root``: this workflow's operator files. With the loop's four flags (`29p`,
    `asama-0/01` D0): one loop job's first step, which writes ``go=true`` or ``go=false`` (a paused scheduled run) to
    ``--github-output``, or stops the job (exit 2) on the kill switch, the budget brake or a trigger or job the loop
    does not have."""
    given = [flag for flag in LOOP_FLAGS if getattr(args, flag) is not None]
    if given:
        if len(given) != len(LOOP_FLAGS):
            raise config.ConfigError("control: the loop's reading needs --control, --job, --event and --github-output")
        if args.job not in wiring.JOBS:
            raise config.ConfigError(f"control: {args.job!r} is not a loop job ({', '.join(wiring.JOBS)})")
        go = config.loop_goes(Path(args.control), args.event)
        with open(args.github_output, "a", encoding="utf-8") as handle:
            handle.write(f"go={str(go).lower()}\n")
        print(f"control {args.job}: " + ("go" if go else "paused (a scheduled run while loop_schedule is not true)"))
        return 0
    root = Path(args.root)
    config.check_control(root)
    config.load_bootstrap(root)
    config.load_policy(root)
    config.load_summary(root)
    stagelock.load(root)  # the stage lock and the counter it names (`asama-0/10a`, test 29)
    print("control ok: kill switch off, budget ok, operator files valid")
    return 0


def cmd_config_value(args: argparse.Namespace) -> int:
    boot = config.load_bootstrap(Path(args.root))
    output(image=boot.image)
    return 0


def _when(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def _unsigned_rival_run(repo: str, token: str, head: str, signed_at: datetime.datetime,
                        now: datetime.datetime) -> bool:
    """E13, W4: the newest failed run judged this head with the rival (`cagir` succeeded) but never signed (`yaz`
    failed), and no state was signed since. Running it again would call the rival again, so it waits a day."""
    try:
        run = ghapi.latest_failed_run(repo, token)
        if run is None or _when(run["created_at"]) <= signed_at:
            return False
        if now - _when(run.get("updated_at") or run["created_at"]) >= datetime.timedelta(days=1):
            return False  # a day has passed: one more try
        jobs = ghapi.run_jobs(repo, run["id"], token)
        if jobs.get("cagir") != "success" or jobs.get("yaz") not in ("failure", "timed_out"):
            return False
        art = ghapi.run_artifact(repo, run["id"], "rival", token)
        if art is None:
            return False
        with zipfile.ZipFile(io.BytesIO(ghapi.download_zip(repo, art["id"], token))) as zf:
            rival_doc = json.loads(tar_file(zf.read("rival.tar"), "rival.json") or b"{}")
        return isinstance(rival_doc, dict) and rival_doc.get("head") == head
    except Exception as exc:  # the runs API only spares a rival call here: when it fails, judge as before
        print(f"::warning::poll could not read the previous failed run: {type(exc).__name__}")
        return False


def cmd_poll(args: argparse.Namespace) -> int:
    """Cheap first look: is there anything new to judge? Installs nothing and verifies nothing.

    The previous state is read unverified here only to decide whether to skip; skipping is the
    safe outcome. Anything that is evaluated goes through ``fetch-state``, which verifies it.
    A commit that keeps failing is parked (one retry a day), stops visibly after a week or at once after an
    isolation fault (E12); a run the operator starts by hand (`workflow_dispatch`) tries it anyway.
    """
    root, out = Path(args.root), Path(args.out)
    boot = config.load_bootstrap(root)
    token = os.environ["GH_TOKEN"]
    repo = os.environ["GITHUB_REPOSITORY"]
    remote = args.remote or f"https://github.com/{boot.brain_repo}.git"
    head = gitio.remote_head(remote, boot.brain_branch)
    art = ghapi.latest_artifact(repo, STATE_ARTIFACT, token)
    if art is None:
        output(skip=False, reupload=False, head=head)
        return 0
    prev_dir = out / "prev"
    prev_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(ghapi.download_zip(repo, art["id"], token))) as zf:
        for name in ("result.json", "result.json.sigstore.json"):
            (prev_dir / name).write_bytes(zf.read(name))
    now = datetime.datetime.now(datetime.timezone.utc)
    dispatched = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"  # the operator asked for this run
    try:
        signed = read_json(prev_dir / "result.json")
        prev = signed["state"]
        braked = signed.get("budget_stop") if signed.get("head") == head else None  # E550
        failing = prev.get("outage_sha") == head
        parked = failing and int(prev.get("outage_count", 0)) >= OUTAGE_RETRY_LIMIT
        stopped = prev.get("outage_stop") if failing else None
        since = prev.get("outage_since")
        given_up = bool(parked and since and now - _when(since) >= datetime.timedelta(days=OUTAGE_GIVE_UP_DAYS))
        seen = {prev["last_accepted_sha"], prev["last_evaluated_sha"]}
    except (KeyError, TypeError, ValueError, AttributeError, json.JSONDecodeError):
        seen, parked, stopped, given_up, braked = set(), False, None, False, None
    created = _when(art["created_at"])
    age = now - created
    reupload = age.days >= 7
    if head not in seen and not dispatched and (stopped or given_up):
        why = f"an isolation fault ({stopped})" if stopped else f"infrastructure failures for {OUTAGE_GIVE_UP_DAYS} days"
        print(f"::error title=Commit stopped for the operator::{head} stopped after {why}. Fix the cause, then run "
              "the workflow by hand (workflow_dispatch) to try it again.")
        output(skip=True, reupload=reupload, head=head)
        return 1
    if head not in seen and isinstance(braked, dict) and not brake_raised(root, boot, prev, braked):
        # A dispatched run waits too: the same allowance would stop the same head again (E550).
        print(f"::warning title=Rival brake::{head} is not judged: the rival's {braked.get('brake')} brake stopped it, "
              "and it is judged by itself once one run may spend more on it: a month brake when the month turns, "
              "any brake when the operator raises it (tohum/29e)")
        output(skip=True, reupload=reupload, head=head)
        return 0
    waiting = parked and age < datetime.timedelta(days=1) and not dispatched  # parked: one retry a day
    if waiting:
        print(f"::notice title=Commit parked::{head} failed {OUTAGE_RETRY_LIMIT} times for infrastructure "
              "reasons and is retried once a day")
    unsigned = head not in seen and not waiting and not dispatched and _unsigned_rival_run(repo, token, head, created, now)
    if unsigned:
        print(f"::notice title=Result never signed::{head} was judged by the rival but `yaz` failed; it is retried "
              "once a day instead of calling the rival every hour")
    output(skip=head in seen or waiting or unsigned, reupload=reupload, head=head)
    return 0


def cmd_licenses(args: argparse.Namespace) -> int:
    """Check a directory of wheels against the license allowlist; stop on any violation."""
    policy = config.load_policy(Path(args.root))
    report = licenses.check_dir(Path(args.wheels), policy.license_allowlist, policy.license_exceptions)
    if args.out:
        write_json(Path(args.out), report)
    for r in report:
        print(f"{r['name']}=={r['version']}: {r['expression']} ({'allowed' if r['allowed'] else 'NOT ALLOWED'})")
    bad = licenses.violations(report)
    if not report or bad:
        print(f"stop: license gate: {', '.join(bad) or 'no wheels found'}", file=sys.stderr)
        return 2
    return 0


def cmd_fetch_state(args: argparse.Namespace) -> int:
    root, out = Path(args.root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    summary_cfg = config.load_summary(root)
    token = os.environ["GH_TOKEN"]
    repo = os.environ["GITHUB_REPOSITORY"]
    art = ghapi.latest_artifact(repo, STATE_ARTIFACT, token)
    reupload = False
    if art is None:
        missing = config.start_missing(summary_cfg)  # where Stage 0 starts: never without its setup (E293)
        if missing:
            raise config.ConfigError("setup/summary.json lacks what Stage 0 needs before it starts (`25`): "
                                     + "; ".join(missing))
        prev = st.initial(summary_cfg, month_now())
        summary("No previous bootstrap state artifact: starting from the setup summary's seed commit.")
    else:
        prev_dir = out / "prev"
        prev_dir.mkdir(exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(ghapi.download_zip(repo, art["id"], token))) as zf:
            for name in ("result.json", "result.json.sigstore.json"):
                (prev_dir / name).write_bytes(zf.read(name))
        verify_signature(prev_dir / "result.json", prev_dir / "result.json.sigstore.json",
                         args.identity, args.sigstore_python)
        signed = read_json(prev_dir / "result.json")
        raw = signed["state"]
        carried = st.migrate(raw, utc_now(), signed)  # an older schema is carried forward, never thrown away (`25`)
        if carried is not raw:
            summary(f"The previous state ({raw.get('schema')}) was carried forward to {st.SCHEMA}.")
        prev = st.rollover(st.validate(carried), month_now())
        created = datetime.datetime.fromisoformat(art["created_at"].replace("Z", "+00:00"))
        reupload = (datetime.datetime.now(datetime.timezone.utc) - created).days >= 7
    write_json(out / "state.json", prev)
    output(reupload=reupload)
    return 0


def cmd_pull(args: argparse.Namespace) -> int:
    root, out = Path(args.root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    boot = config.load_bootstrap(root)
    policy = config.load_policy(root)
    summary_cfg = config.load_summary(root)
    hashes = operator_hashes(root, summary_cfg)  # a vectors or seats hash the summary does not name stops the run (`25`)
    census_missing = census_check(root, summary_cfg)  # a census set unequal to its seed group stops it too (`29zd`)
    # The seed's stage table is loaded here, outside the content guard below: a broken table stops the run
    # (a seed defect, `26a`) instead of turning into the Founder's `pull_error` rejection. It is the table that holds
    # (`stagelock.open_table`): Stage 0's before the operator's lock (`setup/stage.json`, `asama-0/10a`), then the open
    # batch's; a lock that does not match its counter stops the run too (`asama-0/09` test 29).
    table = stagelock.open_table(root)
    # The open stage's rival brake, read here, outside the content guard below: a policy without it stops the run (the
    # operator's to write), never the Founder's `pull_error` (E492). Past the lock the stage's spend counts from the
    # lock (`26e`); Stage 0's state is the one it always was.
    policy.rival_usd_micros(table.stage)
    prev = st.for_stage(read_json(Path(args.state)), table.stage)
    repo = Path(args.work) / "brain.git"
    remote = args.remote or f"https://github.com/{boot.brain_repo}.git"
    base = prev["last_accepted_sha"]
    head = gitio.fetch(repo, remote, boot.brain_branch, base)
    meta = _pull_meta(head, base, prev, hashes)
    if head in (base, prev["last_evaluated_sha"]):
        write_json(out / "meta.json", meta)
        output(skip=True, kind="none", head=head, run_tests=False, run_rival=False, repro=False)
        return 0
    if summary_cfg.epoch is not None:  # outside the content guard: a wrong row is the operator's to fix
        _check_epoch(repo, summary_cfg.epoch)
    waived = config.load_waivers(root)
    reverted = config.load_reverted_exits(root)  # the operator's file: a broken list stops the run, never a rejection
    faults = exam_faults_in_force(repo, summary_cfg, config.load_exam_faults(root))
    meta["exam_faults"] = faults
    try:
        return _pull_classify(boot, policy, summary_cfg, table, prev, repo, base, head, meta, out, waived, reverted,
                              census_missing)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError) as exc:
        # Content of the commit broke a step that should have named it. Rejecting it is the only safe
        # answer that does not wedge the referee: without a signed result the same head comes back every
        # hour and nothing is ever parked (E02). Git, network and operator-file errors still stop the run.
        print(f"::warning::pull could not classify {head}: {type(exc).__name__}: {str(exc)[:200]!r}")
        meta = _pull_meta(head, base, prev, hashes)
        meta.update(kind="rejected", pre_reasons=["pull_error"], waived=waived, exam_faults=faults)
        write_json(out / "meta.json", meta)
        output(skip=False, kind="rejected", head=head, run_tests=False, run_rival=False, repro=False)
        return 0


def _pull_meta(head: str, base: str, prev: dict[str, Any], hashes: dict[str, Any] | None = None) -> dict[str, Any]:
    # Nothing of the stage lock is here: every job reads the table that holds from the run's snapshot itself
    # (`stagelock.open_table`), so Stage 0's meta is the one it always was (E402).
    return {"schema": "snowball-bootstrap-pull/1", "head": head, "base": base, "state": prev, "operator_hashes": hashes,
            "kind": "none", "changed": [], "pre_reasons": [], "evaluate": True,
            "run_tests": False, "run_rival": False, "manifest": None, "exit_request": None, "exit_request_sha256": None,
            "referee_tree_sha256": None, "spec_dir_hashes": {}, "state_repro": [], "reuse_rival": False,
            "waived": [], "module_less": [], "exit_checks": {}, "toy_tree_sha256": None, "honesty_exception": None,
            "reports": [], "exam_faults": []}


OPERATOR_HASHED = (("summary_sha256", "setup/summary.json"), ("vectors_sha256", "vectors"), ("seats_sha256", "seats"),
                   ("policy_sha256", "policy.json"))


def operator_hashes(root: Path, summary_cfg: config.Summary) -> dict[str, Any]:
    """`25` "Bu bölümün özeti": the hashes of the setup summary, `vectors/`, `seats/` and `policy.json` this run read
    (a file's the sha256 of its bytes, a folder's `treehash.dir_hash`), for every signed result and so for Rekor.
    The reference is the summary's `drift.hashes` (`01c`; `config.drift_hashes`): a vectors or seats hash that differs
    from it stops the run here, before any head is judged, with the reason named (`vectors_hash_mismatch`,
    `seats_hash_mismatch`; the operator's to fix, never the Founder's rejection). ``compared`` names what was compared:
    nothing while the summary has no `drift` yet, and the result then says so instead of a check that did not happen.
    A file or folder that is not there hashes as None, and differs from any reference."""
    found: dict[str, Any] = {}
    for key, rel in OPERATOR_HASHED:
        path = root / rel
        found[key] = dir_hash(path) if key in config.DRIFT_HASH_KEYS else (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
    reference = summary_cfg.drift_hashes
    found["compared"] = [] if reference is None else list(config.DRIFT_HASH_KEYS)
    for key in found["compared"]:
        if found[key] != getattr(reference, key):
            raise config.ConfigError(f"{key.split('_')[0]}_hash_mismatch: setup/summary.json drift.hashes.{key} is "
                                     f"{getattr(reference, key)}, this run's {dict(OPERATOR_HASHED)[key]}/ hashes to "
                                     f"{found[key]} (`25`, `01c`)")
    return found


# The seed's census vector groups, each bound to the target it is made from by that target's kind and `base_sha`, never
# by a name (`29zd` (4), review S2 of PR #49): the toy's, whose summary `base_sha` is null (`29za:9-11`, `29o:45-46`), and
# the copy's at the `base_sha` the group was derived at (`29zc:10`, the group's `source`). A later group comes with the
# seed epoch that commits it, and with its row here.
CENSUS_GROUPS = {"census": ("toy", None), "census_copy": ("copy", "4f479013a42f4b750e0784cc2500bd17d932af1a")}
CENSUS_CMD = ("python", "-m", "cases.build", "produce")  # `29za:24-25`: `python -m cases.build produce <tool> <rule>`


def census_groups(root: Path) -> dict[str, tuple[str, dict[str, frozenset[str] | None]]]:
    """The census vector groups of the referee repository's `vectors/vectors.json` (`29zd` (4)), each as its tool and
    its rules, every rule with the units its case carries (`census_copy`'s ``units``, beside ``purpose``) or None (the
    toy's group carries none). No `vectors.json` is no group. A group whose case is not one rule of one tool, or that
    carries units on some cases only, is the seed's defect: the run stops here, never the Founder's rejection."""
    path = root / "vectors" / "vectors.json"
    if not path.is_file():
        return {}
    try:
        seed = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise config.ConfigError(f"vectors/vectors.json is not valid JSON: {exc}") from exc
    found: dict[str, tuple[str, dict[str, frozenset[str] | None]]] = {}
    for name in CENSUS_GROUPS:
        group = seed.get(name) if isinstance(seed, dict) else None
        if group is None:
            continue
        cases = group.get("cases") if isinstance(group, dict) else None
        rules: dict[str, frozenset[str] | None] = {}
        tools: set[str] = set()
        for i, case in enumerate(cases if isinstance(cases, list) and cases else [None]):
            argv = case["cmd"].split() if isinstance(case, dict) and isinstance(case.get("cmd"), str) else []
            listed = case.get("units") if isinstance(case, dict) else None
            if (len(argv) != len(CENSUS_CMD) + 2 or tuple(argv[:len(CENSUS_CMD)]) != CENSUS_CMD or argv[-1] in rules
                    or ("units" in case and not (isinstance(listed, list) and listed
                                                 and all(isinstance(u, str) and u for u in listed)))):
                raise config.ConfigError(f"vectors/vectors.json {name}.cases[{i}] is not one rule of one tool "
                                         "(`29za:24-25`, `29zd`)")
            tools.add(argv[-2])
            rules[argv[-1]] = frozenset(listed) if "units" in case else None
        if len(tools) != 1 or len({each is None for each in rules.values()}) != 1:
            raise config.ConfigError(f"vectors/vectors.json {name}: one tool, and units on every case or on none "
                                     "(`29zd`)")
        found[name] = (tools.pop(), rules)
    return found


def census_check(root: Path, summary_cfg: config.Summary) -> list[str]:
    """`29zd` (4), beside the vectors' hash at every pull that judges a head: each ``targets[].census`` is held equal to
    the seed's group its ``vector`` names, a group bound to that very target (its kind and `base_sha`, `CENSUS_GROUPS`)
    that no earlier target's census names, with the same tool, the same rule ids and for each rule the same units. A
    difference, or a census on a target its group is not bound to, stops the run with the operator's reason
    ``census_set_differs:<index of the target>``: no rule id in it, and never the Founder's rejection. Returns what
    every exit request hears (`29zd` (4)): ``census_missing:<index>`` for each target with no census to which a group of
    the seed is bound."""
    groups = census_groups(root)
    targets = summary_cfg.targets or ()
    named: set[str] = set()
    for i, t in enumerate(targets):
        if t.census is None:
            continue
        group = groups.get(t.census.vector)
        rules = {r.rule_id: None if r.units is None else frozenset(r.units) for r in t.census.rules}
        if (group is None or CENSUS_GROUPS[t.census.vector] != (t.kind, t.base_sha) or t.census.vector in named
                or (t.census.tool, rules) != group):
            raise config.ConfigError(f"census_set_differs:{i}: setup/summary.json targets[{i}].census is not the "
                                     "seed's vector group it names (its tool, rule ids and units per rule; `29zd`); "
                                     "the operator's to fix, never the Founder's rejection")
        named.add(t.census.vector)
    bound = {CENSUS_GROUPS[name] for name in groups}  # the targets the seed's groups are made from
    return [f"census_missing:{i}" for i, t in enumerate(targets) if t.census is None and (t.kind, t.base_sha) in bound]


def exam_faults_in_force(repo: Path, summary_cfg: config.Summary, faults: list[config.ExamFault]) -> list[str]:
    """The signatures of the operator's confirmed exam faults still in force (`29e` "Sınav hatası", E53, E426). An
    entry holds while the exam that judged its head is the one in force: while the last seed epoch's commit (the setup
    seed's when none was delivered) is an ancestor of the head. The next epoch, which brings the exam's fix, ends it
    by itself, so an entry left in place never keeps a later failure of the fixed exam off the Founder's streaks. A
    head the brain does not have is the operator's mistake: the run stops (git's own failure stops it too, E384)."""
    exam = summary_cfg.epoch.commit if summary_cfg.epoch is not None else summary_cfg.seed_commit
    held: set[str] = set()
    for fault in faults:
        if not gitio.has_commit(repo, fault.head):
            raise config.ConfigError(f"control.json exam_faults names {fault.head}, which the brain does not have")
        if gitio.is_ancestor(repo, exam, fault.head):
            held.add(fault.signature)
    return sorted(held)


MAX_REPORTS = 200


def read_reports(tar_bytes: bytes, epochs: frozenset[str] | None = None) -> list[dict[str, Any]]:
    """The brain's reports (`26c` reports/*.json, E93): every regular file directly under the root `reports/` whose name
    ends in `.json`, by path, each read by `reportlife.read_row` (the launcher's reader too, `26l`, E694): ``{stem, id,
    kind, ref, state, sha256}`` and the typed readings the counts need, which never reach the signed result. The reader
    names what a report holds and never turns a report into a reason (it is the Founder's memory, not its code). An
    archive with something other than regular files has no reports to read here: `pull` names that. ``epochs`` are the
    setup summary's delivery commits a confirmation's ``epoch`` must be one of (`reportlife.evidence`, seed-096)."""
    found: list[tuple[str, dict[str, Any]]] = []
    try:
        for path, content, _exec in iter_files(tar_bytes):
            if len(path.parts) != 2 or path.parts[0] != REPORTS_DIR.rstrip("/") or not path.name.endswith(".json"):
                continue
            found.append((path.as_posix(), reportlife.read_row(path.name, content, epochs)))
    except TreeError:
        return []
    return [row for _path, row in sorted(found, key=lambda item: item[0])]


def reports_meta(tar_bytes: bytes, epochs: frozenset[str] | None = None) -> dict[str, Any]:
    """The reports `meta.json` carries: the first ``MAX_REPORTS`` by path, and, only past that cap, how many lie
    beyond it (``reports_unread``), which the counts take as open, never as closed (`26l`). Below the cap the meta is
    what it always was (`test_stage0_unchanged`)."""
    rows = read_reports(tar_bytes, epochs)
    meta: dict[str, Any] = {"reports": rows[:MAX_REPORTS]}
    if len(rows) > MAX_REPORTS:
        meta["reports_unread"] = len(rows) - MAX_REPORTS
    return meta


def seed_trees(tar_bytes: bytes) -> tuple[str | None, str | None]:
    """The hashes of a brain tree's ``spec/tohum/`` and ``seed/`` (`26c` ``seed_epochs[]``); None for one with no files."""
    def one(prefix: str) -> str | None:
        try:
            return tree_hash(tar_bytes, prefix, forbid_operator_names=False)
        except TreeError:
            return None
    return one(SEED_DIRS[0]), one(SEED_DIRS[1])


def _check_epoch(repo: Path, epoch: config.SeedEpoch) -> None:
    """The last seed epoch names a brain commit and that commit's seed trees (`25` 10b). A row that is not its
    commit's is the operator's mistake: the run stops here, so no Founder push is judged against a seed that was
    never delivered."""
    if not gitio.has_commit(repo, epoch.commit):
        raise config.ConfigError(f"setup/summary.json: the last seed epoch's commit {epoch.commit} is not on the brain "
                                 "branch (push the delivery before writing its row)")
    if seed_trees(gitio.archive(repo, epoch.commit, SEED_DIRS)) != (epoch.spec_tohum_sha256, epoch.seed_sha256):
        raise config.ConfigError(f"setup/summary.json: the last seed epoch's hashes are not those of {epoch.commit} "
                                 "(print the row with `seed-epoch`)")


def epoch_commits(summary_cfg: config.Summary) -> frozenset[str]:
    """The setup summary's `seed_epochs[].commit` values (`26c`): the brain commits that delivered a seed (`25` 10b,
    `26l`), each a confirmation's ``epoch`` may name (seed-096)."""
    return frozenset(e.commit for e in summary_cfg.epochs)


def _seed_update(repo: Path, base: str, head: str, meta: dict[str, Any], out: Path, waived: list[str],
                 epochs: frozenset[str]) -> int:
    """The operator's seed delivery itself (`25` 10b): nothing in it is the Founder's, so nothing is judged (E88)."""
    changed = gitio.changed_paths(repo, base, head) if gitio.has_commit(repo, base) else []
    meta.update(kind="seed_update", changed=[shown(p) for p in changed], waived=waived,
                **reports_meta(gitio.archive(repo, head), epochs))  # the brain's reports are named on every result
    write_json(out / "meta.json", meta)
    output(skip=False, kind="seed_update", head=head, run_tests=False, run_rival=False, repro=False)
    return 0


def _well_formed_exit_request(req: Any, table: stages.StageTable) -> bool:
    """`26c`: ``{stage, sha, spec_sha256}``; a batch's request is the same with ``batch`` (`26c:17`). Which form holds
    is the open table's, never the request's (E402): under Stage 0's table there is no batch, so a ``batch`` key is
    malformed as it always was; once the lock opened a stage, the request may name the batch it asks for."""
    batch_key = {"batch"} if table.stage else set()
    return (isinstance(req, dict) and set(req) - batch_key == {"stage", "sha", "spec_sha256"}
            and isinstance(req["stage"], int) and not isinstance(req["stage"], bool) and 0 <= req["stage"] <= 1000
            and isinstance(req["sha"], str) and bool(config.SHA_RE.match(req["sha"]))
            and isinstance(req["spec_sha256"], str) and bool(config.HEX64_RE.match(req["spec_sha256"]))
            and ("batch" not in req or (isinstance(req["batch"], str) and bool(stages.BATCH_RE.match(req["batch"])))))


def _names_its_code(repo: Path, head: str, raw: bytes | None) -> bool:
    """The own-head exit request (`29b` "Çıkış isteği", E630): the request's ``sha`` is a commit under the head from
    which only `exit-request.json` changed (the Founder's ledger rows and reports aside). A commit cannot hold its own
    SHA, so the request names the commit under it whose code is the head's."""
    try:
        req = json.loads((raw or b"").decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False
    sha = req.get("sha") if isinstance(req, dict) else None
    if not (isinstance(sha, str) and config.SHA_RE.match(sha)) or not gitio.has_commit(repo, sha):
        return False
    return (gitio.is_ancestor(repo, sha, head)
            and [p for p in gitio.changed_paths(repo, sha, head) if not is_founder_record(p)] == [EXIT_FILE])


def _base_done(repo: Path, base: str, table: stages.StageTable) -> set[int]:
    """The micro-features the last accepted commit had finished; none when it had no readable manifest (then every
    finished one is new, and module-less red runs for all of them). After the lock opened, a base whose manifest is
    not the open stage's (Stage 0's 18, still there until the Founder's first Stage 1 push) has finished none of it."""
    raw = gitio.file_at(repo, base, MANIFEST_FILE)
    try:
        found = parse_manifest(raw.decode("utf-8")) if raw is not None else None
    except (ManifestError, UnicodeDecodeError):
        return set()
    if found is None or (table.stage and not declares(found, table)):
        return set()
    return set(found.done_mf)


def exit_pin(prev: dict[str, Any], reverted: list[str], stage: int) -> tuple[str | None, bool]:
    """(pinned SHA, released) for the accepted exit the signed state names (E333; the owner's decision of 2026-11-14,
    E590, `tohum/29u`). (A) pins only the SHA it accepted, never `main`: the import takes that SHA from the signed
    result and every later push is judged as any push. The operator's revert of the transfer after a red (B), named in
    ``control.json`` ``reverted_exits``, or a lock that opened a later stage releases it, and the state forgets that
    exit (`25a` "Başarısızlık": the corrected SHA goes through (A) again)."""
    sha = prev.get("exit_accepted_sha")
    if not sha:
        return None, False
    released = stage != 0 or sha in reverted
    return (None if released else sha), released


def _pull_classify(boot: config.Bootstrap, policy: config.Policy, summary_cfg: config.Summary,
                   table: stages.StageTable, prev: dict[str, Any], repo: Path, base: str, head: str,
                   meta: dict[str, Any], out: Path, waived: list[str], reverted: list[str],
                   census_missing: list[str] | None = None) -> int:
    epoch = summary_cfg.epoch
    pinned, meta["exit_released"] = exit_pin(prev, reverted, table.stage)
    if epoch is not None and head == epoch.commit:
        return _seed_update(repo, base, head, meta, out, waived, epoch_commits(summary_cfg))
    pre: list[str] = []
    base_ok = gitio.has_commit(repo, base)
    if not base_ok:
        pre.append("base_unreachable")
    elif not gitio.is_ancestor(repo, base, head):
        pre.append("history_rewritten")
    changed = gitio.changed_paths(repo, base, head) if base_ok else []
    names = changed + gitio.tree_paths(repo, head)
    if not all(map(is_utf8_name, names)):
        pre.append("non_utf8_path")  # canonical JSON cannot hold such a name: keep it out of meta.json, say so once
    elif any(path_problem(p) for p in names):
        pre.append("unsafe_path")  # a control character, a .git component, ':' or '\\' (E03, E04)
    changed = [shown(p) for p in changed]
    tar_bytes = gitio.archive(repo, head)
    readable = not {"non_utf8_path", "unsafe_path"} & set(pre)
    trees = seed_trees(tar_bytes) if readable else (None, None)
    meta.update(reports_meta(tar_bytes, epoch_commits(summary_cfg)) if readable  # `26c`, E93: named in the signed
                else {"reports": []})  # result; a confirmation's epoch is one of the summary's (`26l`, seed-096)
    # While the head's seed is the last epoch's commit's, the seed paths in the diff from the last accepted commit are
    # the operator's delivery, not the Founder's change (`25` 10b, E88); any other seed is checked below. Git compares
    # them: a mode change counts (the tree hashes leave the executable bit out) and an unreadable tree is no excuse
    # to charge the delivery to the Founder (E184).
    epoch_seed = epoch is not None and gitio.same_under(repo, epoch.commit, head, SEED_DIRS)
    own = [p for p in changed if not (epoch_seed and is_seed_path(p))]
    exit_raw = gitio.file_at(repo, head, EXIT_FILE)  # from its blob: readable even when another name is not
    exit_sha = hashlib.sha256(exit_raw).hexdigest() if exit_raw is not None else None
    judged = [p for p in own if not is_founder_record(p)]  # the Founder's ledger rows may ride along
    own_head = False  # a code push whose head is its own exit request (E630)
    if judged == [EXIT_FILE]:
        kind = "exit"  # the same bytes asked for again alone are a request again, judged again
    else:
        # In a code push, a file byte for byte a request the referee rejected is ignored (`asama-0/10`, `26c`, E97):
        # left in place it does not make the push "not alone".
        left_in_place = exit_sha is not None and exit_sha == prev.get("rejected_exit_request")
        if left_in_place:
            own = [p for p in own if p != EXIT_FILE]
        kind, reasons = classify(own)
        pre += reasons
        if EXIT_FILE in judged and not left_in_place:
            # Code beside a request is one exit request when the request is the head's own commit on top of the code
            # (E630): the push is judged as code, and its exit only once that code is accepted. Anything else is not
            # alone, as it always was.
            own_head = not reasons and _names_its_code(repo, head, exit_raw)
            if not own_head:
                pre.append("exit_request_not_alone")
    if pinned and kind in ("spec", "code", "exit") and any(p.startswith("referee/") for p in own):
        # After (A) the push is judged as any push (E590, `29u`); one that changes `referee/` while (B) runs the pinned
        # SHA's referee tree is named, never refused: `main`'s referee code now differs from the one the import took.
        meta["referee_ahead_of_exit"] = pinned
    if {"base_unreachable", "history_rewritten", "non_utf8_path", "unsafe_path"} & set(pre):  # nothing can be read safely
        kind = "rejected"
    own_head = own_head and kind == "code"
    exit_asked = kind == "exit" or own_head
    pre += [f"not_regular_file:{x}" for x in gitio.special_entries(repo, head)][:20]
    if len(tar_bytes) > boot.limits.max_tree_bytes:
        pre.append("tree_too_large")
    if readable:
        if trees[0] is None:
            pre.append("seed_tree_missing")
        elif not (epoch_seed if epoch is not None else trees[0] == summary_cfg.seed_tree_sha256):
            pre.append("seed_tree_mismatch")  # the head's seed is not the one the summary names (`29b`)

    manifest = None
    finished: set[int] = set()
    if kind in ("code", "exit"):
        for stage_dir in (f"spec/asama-{s}" for s in range(table.stage + 1)):  # code is built under a frozen spec (`02`)
            frozen = prev["frozen_specs"].get(stage_dir)
            try:
                current = tree_hash(tar_bytes, stage_dir, forbid_operator_names=False)
            except TreeError:
                current = None
            if frozen is None:
                pre.append("spec_not_frozen")
            elif frozen != current:
                pre.append("spec_changed_after_freeze")
        raw = tar_file(tar_bytes, MANIFEST_FILE)
        if raw is None:
            pre.append("manifest_missing")
        else:
            try:
                manifest = parse_manifest(raw.decode("utf-8"))
                pre += check_stage(manifest, table)
                for lock in manifest.lockfiles:
                    content = tar_file(tar_bytes, lock)
                    if content is None:
                        pre.append(f"lockfile_missing:{lock}")
                    else:
                        parse_lockfile(content.decode("utf-8"))
            except (ManifestError, UnicodeDecodeError) as exc:
                pre.append(f"manifest_invalid:{str(exc)[:200]}")
        meta["manifest"] = None if manifest is None else {
            "tests": [{"id": t.id, "cmd": t.cmd, "stage": t.stage} for t in manifest.tests],
            "done_mf": list(manifest.done_mf), "lockfiles": list(manifest.lockfiles)}
        if manifest is not None and base_ok:
            # Module-less red (`asama-0/14`): for the micro-features this push finishes, and at the exit for all.
            before = set() if exit_asked else _base_done(repo, base, table)
            meta["module_less"] = [k for k in manifest.done_mf if k not in before]
            if own_head:  # what the code alone asks for; the rest is the exit's (#modulsuz), judged after the code
                code_before = _base_done(repo, base, table)
                meta["module_less_code"] = [k for k in manifest.done_mf if k not in code_before]
        # A finished micro-feature stays finished: its vector group, and for MF17 the wiring check, run on every push
        # after the one it entered done_mf in (`asama-0/14`, `29a`), so no push may declare fewer (E292).
        accepted_done = _base_done(repo, base, table) if base_ok else set()
        declared = set(manifest.done_mf) if manifest is not None else set()
        finished = accepted_done | declared
        if manifest is not None:
            pre += [f"done_mf_withdrawn:MF{k}" for k in sorted(accepted_done - declared)]

    # The Founder's ledger on every push the referee judges (`00a`; `asama-0/10` #kurucu-defteri, E107, E280): a spec
    # or code push has the rows it adds checked here, before the tests and the rival; the exit, the whole file.
    ledger_base = gitio.file_at(repo, base, LEDGER_FILE) if kind in ("spec", "code", "exit") else None
    if kind in ("spec", "code"):
        pre += ledgercheck.check(tar_file(tar_bytes, LEDGER_FILE), ledger_base, whole=False)
    # The loop workflow's wiring on every code push once its micro-feature is finished, and at the exit (`asama-0/14`).
    if kind == "code" and wiring.due(table, finished):
        pre += wiring.check(wiring.files_in(exitchecks.referee_files(tar_bytes)))

    if exit_asked:
        meta["exit_request_sha256"] = exit_sha  # rejected, these bytes are ignored in later pushes (E97)
        exit_pre: list[str] = []
        try:
            req = json.loads((exit_raw or b"").decode("utf-8"))
        except (ValueError, RecursionError):  # bad UTF-8 or JSON, or nested deeper than the parser goes
            req = None
        if not _well_formed_exit_request(req, table):
            exit_pre.append("exit_request_malformed")
        else:
            meta["exit_request"] = req
            # Which exit a request may ask for is the open table's (E402). Before the lock, Stage 0's alone, judged as it
            # always was (`02`; under Stage 0's table no request has a batch). Past it, this seed signs only the open
            # batch's (A), under its stage's frozen spec (`02` 6, `asama-1/13` 2, `26c:17`; E378): a request with no
            # batch is the stage's own exit, not this seed's to judge.
            batch = req.get("batch")
            if table.stage:
                wrong_stage = batch is None or req["stage"] != table.stage
                spec_dir = f"spec/asama-{req['stage']}" if batch is not None else "spec/asama-0"
            else:
                wrong_stage, spec_dir = req["stage"] != 0, "spec/asama-0"
            if wrong_stage:
                exit_pre.append("exit_request_wrong_stage")
            elif batch != table.batch:
                exit_pre.append("exit_request_wrong_batch")
            if req["sha"] != base and not own_head:  # an own-head request names its own code (E630)
                exit_pre.append("exit_request_sha_is_not_last_accepted")
            if req["spec_sha256"] != prev["frozen_specs"].get(spec_dir):
                exit_pre.append("exit_request_spec_hash_mismatch")
        try:
            meta["referee_tree_sha256"] = tree_hash(tar_bytes, "referee")
        except TreeError as exc:
            exit_pre.append(f"referee_tree:{exc}")
        # The (A) conditions read from the archive (E162's follow-up): their results go to `decide`, not here, so the
        # tests still run and one request hears everything that is missing.
        meta["exit_checks"], meta["toy_tree_sha256"] = exitchecks.run(
            tar_bytes, tar_file(tar_bytes, LEDGER_FILE), ledger_base, summary_cfg.targets)
        if census_missing:  # `29zd` (4): a target whose census group exists and that has no census; `decide` names it
            meta["census_missing"] = list(census_missing)
        # The exit's other reasons may quote the Founder's paths too; none says a target's name in clear (E290).
        names = exitchecks.target_names(summary_cfg.targets)
        if own_head:  # the request's own reasons wait for the code's verdict (E630): `decide` judges them after it
            meta["exit_own_head"] = True
            meta["exit_pre_reasons"] = sorted({exitchecks.withheld_reason(r, names) for r in exit_pre})
        else:
            pre += exit_pre
        pre = [exitchecks.withheld_reason(r, names) for r in pre]
        # The owner's exceptions, named in the signed result (`02`, E287, E294, E561), each under its summary key, with
        # the commitment beside it (what the carried stage measures) or None (E297, E562); none leaves meta as it is.
        for anchor, exception, carry in summary_cfg.owner_exceptions():
            meta[config.OWNER_EXCEPTIONS[anchor].exception] = {
                "stage": exception.stage, "carry_to": exception.carry_to,
                "reason": exitchecks.withheld(exception.reason, names), "carry_commitment": carry}

    if kind == "spec":
        for d in spec_stage_dirs(own):
            try:
                meta["spec_dir_hashes"][d] = tree_hash(tar_bytes, d, forbid_operator_names=False)
            except TreeError:
                pre.append(f"spec_dir_empty:{d}")

    needs_rival = kind in ("spec", "code")
    # A valid rival result whose reproducers never ran is reused for the same head, not asked for again (E20).
    pending = prev.get("pending_rival")
    reuse = needs_rival and isinstance(pending, dict) and pending.get("sha") == head
    if needs_rival and not reuse:
        # What the rival may spend on this head (E550): with nothing left, and no other reason to reject it, the head
        # is not judged (`budget`), and `poll` passes it until the allowance grows (`brake_raised`).
        allowed, brake = rival_allowance(policy, boot.rival.per_run_cap_usd_micros, prev, table.stage)
        meta["rival_allowance"] = {"usd_micros": allowed, "brake": brake}
        if allowed <= 0 and not pre:
            pre.append("budget")
    meta.update(kind=kind, changed=own, pre_reasons=sorted(set(pre)), waived=waived)
    meta["run_tests"] = kind in ("code", "exit") and not pre
    meta["run_rival"] = needs_rival and not pre and not reuse
    meta["reuse_rival"] = reuse and not pre
    # Every code head (an exit request too) is checked again for the proven defects and open claims the state
    # keeps (E07, E08): the `yeniden` job runs them even when the rival finds nothing or is not called.
    if meta["run_tests"]:
        meta["state_repro"] = ([e["key"] for e in prev.get("open_refutations", []) if e["key"] not in waived]
                               + [c["id"] for c in prev.get("open_claims", []) if c["reproducer"] is not None])
        # The brain's own map (`29t`, E585): read here, run in `kos`, judged in `decide`; never a pre-reason, so the
        # tests and the rival still run and the push hears everything (as `exit_checks`).
        meta["self_map"] = selfmap.read(tar_bytes)
    repro = bool(meta["state_repro"]) or (meta["reuse_rival"] and any("reproducer" in a for a in pending["rival"]["attempts"]))
    write_json(out / "meta.json", meta)
    (out / "brain.tar").write_bytes(tar_bytes)
    # The rival's diff holds neither the Founder's ledger and reports (E10, E153) nor a delivered seed: a seed path
    # still in it here is the epoch's (any other seed change is rejected before the rival), not the Founder's (E88).
    (out / "diff.patch").write_text(gitio.diff_text(repo, base, head, exclude=HIDDEN_NAMES, exclude_dirs=HIDDEN_DIRS + SEED_DIRS)
                                    if base_ok else "", encoding="utf-8")
    output(skip=False, kind=kind, head=head, run_tests=meta["run_tests"], run_rival=meta["run_rival"], repro=repro,
           exit_request=exit_asked)
    return 0


def cmd_fetch_deps(args: argparse.Namespace) -> int:
    pulled, out = Path(args.pulled), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = read_json(pulled / "meta.json")
    tar_bytes = (pulled / "brain.tar").read_bytes()
    locks = (meta.get("manifest") or {}).get("lockfiles", [])
    scratch = Path(args.work)
    scratch.mkdir(parents=True, exist_ok=True)
    for i, lock in enumerate(locks):
        content = tar_file(tar_bytes, lock)
        if content is None:
            raise SystemExit(f"lock file {lock} disappeared")
        parse_lockfile(content.decode("utf-8"))
        lock_path = scratch / f"lock-{i}.txt"
        lock_path.write_bytes(content)
        argv = [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:", "--require-hashes",
                "--python-version", "3.12", "--implementation", "cp",
                "--abi", "cp312", "--abi", "abi3", "--abi", "none"]
        for plat in PIP_PLATFORMS:
            argv += ["--platform", plat]
        argv += ["--index-url", "https://pypi.org/simple", "--dest", str(out), "-r", str(lock_path)]
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise SystemExit(f"pip download failed for {lock}: {proc.stderr[-1000:]}")
    wheels = {p.name: canon.sha256_file(str(p)) for p in sorted(out.glob("*.whl"))}
    write_json(out / "wheels.json", wheels)
    return 0


def _runner(boot: config.Bootstrap, src: Path, deps: Path, vectors: Path, lockfiles: list[str]) -> DockerRunner:
    return DockerRunner(image=boot.image, src_dir=str(src.resolve()), deps_dir=str(deps.resolve()),
                        vectors_dir=str(vectors.resolve()), lockfiles=tuple(lockfiles))


@dataclass(frozen=True)
class Kos:
    """One push as `kos` reads it from the verified snapshot, pulled tree and wheels: the same for every part and the
    join (E440)."""

    boot: config.Bootstrap
    table: stages.StageTable
    meta: dict[str, Any]
    tar_bytes: bytes
    src: Path
    push: parts.Push


def _kos(args: argparse.Namespace) -> Kos:
    root, pulled = Path(args.root), Path(args.pulled)
    boot = config.load_bootstrap(root)
    policy = config.load_policy(root)
    meta = read_json(pulled / "meta.json")
    table = stagelock.open_table(root)  # the snapshot's lock and counter, as `pull` read them (`asama-0/10a`, E402)
    tar_bytes = (pulled / "brain.tar").read_bytes()
    src = Path(args.work) / "src"
    extract(tar_bytes, src, boot.limits.max_tree_bytes)
    manifest = meta["manifest"]
    done = tuple(manifest["done_mf"])
    groups = applied(root / "vectors", done, table=table, tree=src)
    push = parts.Push(
        head=meta.get("head"), tests=[t for t in manifest["tests"] if t["stage"] <= table.stage], groups=groups,
        asked=call_inputs(groups),
        units=[(k, t["id"]) for k, t in units(table, meta.get("module_less") or [], manifest["tests"])],
        lic=licenses.check_dir(Path(args.deps), policy.license_allowlist, policy.license_exceptions),
        self_map=selfmap.to_run(meta.get("self_map")),
        policy_reads=policyreads.plan(root / "vectors", table.stage),  # seed-053, E588: the loop's reads, asked
        missing=missing_groups(root / "vectors", done, table, tree=src))
    return Kos(boot, table, meta, tar_bytes, src, push)


def _run_part(args: argparse.Namespace, kos: Kos, part: int, count: int) -> dict[str, Any]:
    """Part ``part`` of ``count`` in this job's own sandbox: containers with the pushed tree, the locked wheels and
    `/vec`; module-less red on its own trees."""
    root, boot, manifest = Path(args.root), kos.boot, kos.meta["manifest"]
    vec = fixtures(root / "vectors", Path(args.work) / "vec")  # `/vec` without the expected values
    runner = _runner(boot, kos.src, Path(args.deps), vec, manifest["lockfiles"])

    def module_less(mine: Any) -> list[dict[str, Any]]:
        return run_module_less(
            lambda tree: _runner(boot, tree, Path(args.deps), vec, manifest["lockfiles"]),
            kos.tar_bytes, Path(args.work) / "module-less", kos.table, kos.meta.get("module_less") or [],
            manifest["tests"], boot.limits.test_timeout_s, boot.limits.max_tree_bytes, mine=mine)

    def self_map() -> dict[str, Any]:  # the tests' sandbox and time limit, on the pushed tree without the map (E585)
        return selfmap.run(lambda where: _runner(boot, where, Path(args.deps), vec, manifest["lockfiles"]),
                           kos.tar_bytes, Path(args.work) / "self-map", kos.push.self_map, boot.limits.test_timeout_s,
                           boot.limits.max_tree_bytes)
    def policy_reads() -> dict[str, Any]:  # the tests' sandbox, time limit and pushed tree (E588, `29v`)
        return policyreads.run(runner, boot.limits.test_timeout_s)
    return parts.run_part(kos.push, part, count, runner, boot.limits.test_timeout_s, module_less, self_map,
                          policy_reads)


def _write_run(out: Path, run: dict[str, Any]) -> int:
    write_json(out / "run.json", run)
    output(green=run["green"])
    return 0


def cmd_run_tests(args: argparse.Namespace) -> int:
    """`kos` in one job: the push as one part, joined at once (E440). The workflow runs `run-part` in parallel jobs and
    `join-parts` after them; on the same answers both write this `run.json`."""
    kos = _kos(args)
    return _write_run(Path(args.out), parts.join(kos.push, [_run_part(args, kos, 0, 1)]))


def cmd_run_part(args: argparse.Namespace) -> int:
    """One part of `kos` (E440): `part.json`, what this part ran and every vector call's answer; it judges nothing."""
    part, count = parts.part_of(args.part)
    kos = _kos(args)
    write_json(Path(args.out) / "part.json", _run_part(args, kos, part, count))
    return 0


def cmd_join_parts(args: argparse.Namespace) -> int:
    """`run.json` from every part's `part.json`, each read from its artifact only if the artifact's hash is the one its
    job output named (``--part TAR=SHA``, in part order). A part without its artifact or its hash stops the join."""
    kos = _kos(args)
    records = []
    for place, item in enumerate(args.part or []):
        tar, _sep, sha = item.rpartition("=")
        if not sha or not Path(tar).is_file():
            raise PartError(f"part {place}: no artifact or no hash ({item!r}): the part did not finish")
        dest = Path(args.work) / f"part-{place}"
        unpack(Path(tar), sha, dest)
        records.append(read_json(dest / "part.json"))
    return _write_run(Path(args.out), parts.join(kos.push, records))


def _pages(tar_bytes: bytes, kind: str, stage: int) -> dict[str, str]:
    """The pages beside the rival's diff: the seed's for the kind of push and, beside code, the stage pages the open
    table copies (`stages.STAGE_PAGES`, `26e`; E493): Stage 0's before the lock, Stage 1's past it."""
    pages: dict[str, str] = {}
    prefixes = [f"spec/tohum/{p}" for p in (SPEC_PAGES if kind == "spec" else CODE_PAGES)]
    if kind != "spec":
        prefixes += [f"spec/{p}" for p in stages.STAGE_PAGES[stage]]
    for prefix in prefixes:
        found = tar_page(tar_bytes, prefix)
        if found:
            pages[found[0]] = found[1]
    return pages


def cmd_rival(args: argparse.Namespace) -> int:
    root, pulled, out = Path(args.root), Path(args.pulled), Path(args.out)
    boot = config.load_bootstrap(root)
    policy = config.load_policy(root)
    stage = stagelock.open_table(root).stage  # the snapshot's lock, as `pull` read it: the brake and the stage pages
    meta = read_json(pulled / "meta.json")
    tar_bytes = (pulled / "brain.tar").read_bytes()
    tree = Path(args.work) / "tree"
    extract(tar_bytes, tree, boot.limits.max_tree_bytes)
    seat = extract_seat_prompt((root / "seats" / SEATS_FILE).read_text(encoding="utf-8"))
    changed = [p for p in meta["changed"] if not hidden(p)]  # the Founder's ledger is not the rival's to see (E10)
    diff = (pulled / "diff.patch").read_text(encoding="utf-8")
    context = build_context(meta["kind"], meta["base"], meta["head"], changed, diff,
                            _pages(tar_bytes, meta["kind"], stage), open_claims=meta["state"].get("open_claims", []))
    outcome = RivalOutcome(prompt_diff_chars=len(diff))  # seed-055: the diff's share of the request, in code points
    try:
        run_rival(boot.rival, claude_bin=resolve_claude(args.claude), seat_prompt=seat, context=context,
                  tree_root=tree,
                  budget_usd_micros=rival_allowance(policy, boot.rival.per_run_cap_usd_micros, meta["state"], stage)[0],
                  max_prompt_chars=boot.limits.max_prompt_chars, out=outcome)
    finally:  # on every path, an interrupt too: what the run spent must reach `decide` (E13)
        result = outcome.as_dict()
        result["head"] = meta["head"]  # `poll` reads it from a run whose result was never signed
        write_json(out / "rival.json", result)
    output(has_repro=result["reproducer_count"] > 0 and result["verdict"] in ("refuted", "not_refuted"))
    outage = [r for r in result["reasons"] if str(r).startswith("api_error")]
    if outage:  # the job stays green so rival.json reaches `decide`, which books the cost and retries the commit
        print(f"::warning title=The seed rival could not run::{', '.join(outage)}")
    rejected = [r for r in result["reasons"] if str(r).startswith("request_rejected")]
    if rejected:
        print(f"::warning title=The API rejected the rival's request::{', '.join(rejected)}")
    return 0


def cmd_reproduce(args: argparse.Namespace) -> int:
    """The rival's reproducers (of this run, or of the pending result a retry reuses, E20) and the state's
    (proven defects and open claims, E07 E08), each on the head and, if it showed, on an empty tree (E09)."""
    root, pulled, out = Path(args.root), Path(args.pulled), Path(args.out)
    boot = config.load_bootstrap(root)
    meta = read_json(pulled / "meta.json")
    state = meta.get("state") or {}
    rival_file = Path(args.rival) / "rival.json"
    rival = read_json(rival_file) if rival_file.exists() else None
    if rival is None and meta.get("reuse_rival"):
        rival = (state.get("pending_rival") or {}).get("rival")
    attempts = rival["attempts"] if rival and rival.get("verdict") in ("refuted", "not_refuted") else []
    work = Path(args.work)
    src = work / "src"
    extract((pulled / "brain.tar").read_bytes(), src, boot.limits.max_tree_bytes)
    work.mkdir(parents=True, exist_ok=True)
    empty = Path(tempfile.mkdtemp(prefix="control-", dir=work))  # the control tree: nothing in it at all
    empty.chmod(0o755)  # mkdtemp makes it 0700; the container's user (65534) must be able to copy it like /src
    locks = (meta.get("manifest") or {}).get("lockfiles", [])
    vec = fixtures(root / "vectors", work / "vec")  # `/vec` without the expected values, as in run-tests
    runner = _runner(boot, src, Path(args.deps), vec, locks)
    control = _runner(boot, empty, Path(args.deps), vec, [])
    timeout = boot.limits.reproducer_timeout_s
    repro = run_reproducers(runner, attempts, timeout, control=control)
    wanted = set(meta.get("state_repro") or [])
    entries = ([{"key": e["key"], "source": "refutation", "reproducer": e["reproducer"]}
                for e in state.get("open_refutations", []) if e["key"] in wanted]
               + [{"key": c["id"], "source": "claim", "reproducer": c["reproducer"]}
                  for c in state.get("open_claims", []) if c["id"] in wanted and c["reproducer"] is not None])
    state_results = run_state_reproducers(runner, entries, timeout, control=control)
    write_json(out / "repro.json", {"results": repro, "state": state_results})
    return 0


def cmd_canary(args: argparse.Namespace) -> int:
    """The exit request's canary (seed-058, `29z`): the brain's own `runner.contained run`, once, outside any container
    and in a job with no secret and no permission. Its statuses go out as the step's one output; the job stays green
    whatever the brain answers, so `decide` reads the answer and not a failed job."""
    root, pulled = Path(args.root), Path(args.pulled)
    boot = config.load_bootstrap(root)
    tar_bytes = (pulled / "brain.tar").read_bytes()
    work = Path(args.work)
    tree = work / "src"
    extract(tar_bytes, tree, boot.limits.max_tree_bytes)
    found = exitcanary.run(root, tar_bytes, tree, work / "canary")
    output(canary=",".join(found))
    summary(f"## Exit canary: `{','.join(found)}`")
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    root, pulled, out = Path(args.root), Path(args.pulled), Path(args.out)
    policy = config.load_policy(root)
    meta = read_json(pulled / "meta.json")

    def optional(path: str | None, name: str) -> Any:
        if not path:
            return None
        p = Path(path) / name
        return read_json(p) if p.exists() else None

    run = optional(args.run, "run.json")
    rival = optional(args.rival, "rival.json")
    repro_doc = optional(args.repro, "repro.json")
    jobs = dict(item.split("=", 1) for item in args.job or [])
    result = decide(meta, run, rival, None if repro_doc is None else repro_doc["results"], jobs,
                    policy.rival_min_attempts, policy.repeat_reject_limit,
                    state_repro=None if repro_doc is None else repro_doc.get("state", []), now=utc_now(),
                    table=stagelock.open_table(root),  # the snapshot's, as `pull` read it (E402)
                    canary=args.canary)  # the `kanarya` job's output, untrusted text (seed-058, `29z`)
    result["run"] = {"id": os.environ.get("GITHUB_RUN_ID", "local"),
                     "attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1")}
    write_json(out / "result.json", result)
    lines = [f"## Bootstrap referee: {result['verdict']}", "",
             f"- kind: `{result['kind']}`", f"- head: `{result['head']}`", f"- base: `{result['base']}`"]
    for r in result["reasons"]:
        lines.append(f"- reason: `{r['kind']}` {r.get('test_id', '')} `{r['ref']}`")
    for sig in result["learning"]["not_learning"]:
        lines.append(f"- **not learning**: `{sig}` rejected {policy.repeat_reject_limit} or more times in a row")
    for warning in result["warnings"]:
        lines.append(f"- **warning**: `{warning}`")
    for r in result["exit"].get("reasons", []):  # an own-head request's exit, judged after its code (E630)
        lines.append(f"- exit reason: `{r['kind']}` `{r['ref']}`")
    if result["exit"].get("not_judged"):
        lines.append(f"- exit not judged: `{result['exit']['not_judged']}`")
    if result["exit"].get("transferable"):
        lines.append(f"- **transferable**: referee tree `{result['exit']['referee_tree_sha256']}`")
    summary("\n".join(lines))
    # What only the operator can act on is said where GitHub shows it; the run itself stays green and signs.
    streak = [w for w in result["warnings"] if w.startswith("rival_side_streak")]
    if streak:
        print(f"::warning title=Rival-side failures::{streak[0]}: the rival itself failed on consecutive pushes "
              "(model, verdict, refusal, budget); none of it counts against the Founder")
    rejected = [w for w in result["warnings"] if w.startswith("request_rejected")]
    if rejected:
        print(f"::warning title=Request rejected by the API::{', '.join(rejected)}")
    groups = [w.split(":", 1)[1] for w in result["warnings"] if w.startswith("vector_group_missing:")]
    if groups:
        print(f"::warning title=Seed vector groups missing::{', '.join(groups)}: a finished micro-feature owns them "
              "but the seed has no vectors yet; the exit waits for them (a seed epoch adds them, not the Founder)")
    if result["state"].get("outage_stop"):
        print(f"::error title=Stopped for the operator::{result['state']['outage_stop']} on {result['head']}: the "
              "referee will not retry it by itself")
    output(verdict=result["verdict"])
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    output(sha256=pack_dir(Path(args.dir), Path(args.out)))
    return 0


def cmd_unpack(args: argparse.Namespace) -> int:
    unpack(Path(args.tar), args.sha256, Path(args.out))
    return 0


def cmd_seed_hash(args: argparse.Namespace) -> int:
    tar_bytes = gitio.archive(Path(args.brain), args.commit)
    print(tree_hash(tar_bytes, "spec/tohum", forbid_operator_names=False))
    return 0


def cmd_seed_epoch(args: argparse.Namespace) -> int:
    """The ``seed_epochs[]`` row of a seed delivery (`25` 10b, `26c`): the delivered brain commit with its seed trees,
    and the ``seed/bootstrap/`` the referee runs (read from ``--source``, by default the brain commit itself)."""
    brain = Path(args.brain)
    commit = gitio.git(brain, "rev-parse", "--verify", f"{args.commit}^{{commit}}").decode().strip()
    spec_tohum, seed = seed_trees(gitio.archive(brain, commit, SEED_DIRS))
    if spec_tohum is None:
        raise TreeError(f"no files under spec/tohum/ at {commit}: that is not a seed delivery")
    source = Path(args.source) if args.source else brain
    bootstrap = tree_hash(gitio.archive(source, args.source_commit or commit, ("seed/bootstrap",)), "seed/bootstrap",
                          forbid_operator_names=False)
    print(canon.dump({"commit": commit, "spec_tohum_sha256": spec_tohum, "seed_sha256": seed,
                      "bootstrap_sha256": bootstrap}), end="")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    log = run_import(Path(args.result), Path(args.bundle), args.identity, args.sigstore_python,
                     args.brain, args.referee, args.toy)  # `--toy ""` stops (E498)
    print(json.dumps(log, indent=2, sort_keys=True))
    return 0


def cmd_stage_open(args: argparse.Namespace) -> int:
    """`25a` 9, `asama-0/10a` "Kilidin açılışı": after Stage 0's PASS row, write ``setup/stage.json`` (`26c`)."""
    lock = stagelock.open_stage(Path(args.referee), Path(args.toy), Path(args.copy), args.ref, args.identity,
                                args.sigstore_python)
    print(json.dumps(lock, indent=2, sort_keys=True))
    print("Review setup/stage.json in the referee checkout, then commit and push it yourself.")
    return 0


def cmd_drill_fixtures(args: argparse.Namespace) -> int:
    """`25a` 7, `26f` "Canlı prova fikstürleri": after the import and before the activation, the live revert-drill
    fixtures of the counter's last transfer, written to ``--out`` alone; only counts, the value's sha256 and its size
    are printed (E499)."""
    done = drillfixtures.produce(Path(args.referee), Path(args.toy), args.toy_ref, Path(args.brain), Path(args.catalog),
                                 Path(args.out), drillfixtures.DockerSandbox(args.node_image))
    print(json.dumps(done, indent=2, sort_keys=True))
    print("Write the file's content as the referee secret loop.yml names for the fixtures; record only value_sha256.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="snowball_bootstrap")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, fn, *opts: tuple[str, dict]) -> None:
        p = sub.add_parser(name)
        for flag, kw in opts:
            p.add_argument(flag, **kw)
        p.set_defaults(fn=fn)

    root = ("--root", {"default": "."})
    req = {"required": True}
    add("control", cmd_control, root, ("--control", {"help": "a loop job's control.json (`29p`)"}),
        ("--job", {}), ("--event", {}), ("--github-output", {}))
    add("config-value", cmd_config_value, root)
    add("poll", cmd_poll, root, ("--out", req), ("--remote", {}))
    add("licenses", cmd_licenses, root, ("--wheels", req), ("--out", {}))
    add("fetch-state", cmd_fetch_state, root, ("--out", req), ("--identity", req), ("--sigstore-python", req))
    add("pull", cmd_pull, root, ("--state", req), ("--work", req), ("--out", req), ("--remote", {}))
    add("fetch-deps", cmd_fetch_deps, ("--pulled", req), ("--work", req), ("--out", req))
    add("run-tests", cmd_run_tests, root, ("--pulled", req), ("--deps", req), ("--work", req), ("--out", req))
    add("run-part", cmd_run_part, root, ("--part", {"required": True, "help": "K/N: part K of N, from 0 (E440)"}),
        ("--pulled", req), ("--deps", req), ("--work", req), ("--out", req))
    add("join-parts", cmd_join_parts, root, ("--pulled", req), ("--deps", req), ("--work", req), ("--out", req),
        ("--part", {"action": "append", "help": "TAR=SHA256 of each part's artifact, in part order"}))
    add("rival", cmd_rival, root, ("--pulled", req), ("--work", req), ("--out", req),
        ("--claude", {"help": "path of the claude CLI (default: the one on PATH)"}))
    add("reproduce", cmd_reproduce, root, ("--pulled", req), ("--deps", req), ("--rival", req),
        ("--work", req), ("--out", req))
    add("canary", cmd_canary, root, ("--pulled", req), ("--work", req))
    add("decide", cmd_decide, root, ("--pulled", req), ("--run", {}), ("--rival", {}), ("--repro", {}),
        ("--job", {"action": "append"}), ("--canary", {"help": "the kanarya job's output (an exit request's)"}),
        ("--out", req))
    add("pack", cmd_pack, ("--dir", req), ("--out", req))
    add("unpack", cmd_unpack, ("--tar", req), ("--sha256", req), ("--out", req))
    add("seed-hash", cmd_seed_hash, ("--brain", req), ("--commit", req))
    add("seed-epoch", cmd_seed_epoch, ("--brain", req), ("--commit", req),
        ("--source", {"help": "repository whose seed/bootstrap/ the referee runs (default: the brain)"}),
        ("--source-commit", {"help": "commit of --source (default: --commit)"}))
    add("import", cmd_import, ("--result", req), ("--bundle", req), ("--identity", req),
        ("--sigstore-python", req), ("--brain", dict(req, help="the brain repository (URL or path) the commit is in")),
        ("--referee", dict(req, help="the referee repository (URL or path): its main is cloned bare, built on and "
                                     "pushed to; no checkout is read or written")),
        ("--toy", {"help": "the toy target's repository (URL or path), at Stage 0's exit"}))
    add("stage-open", cmd_stage_open, ("--referee", dict(req, help="the referee repository's local checkout")),
        ("--toy", dict(req, help="a local clone of the toy target")),
        ("--copy", dict(req, help="a local clone of the copy target")),
        ("--ref", {"default": stagelock.DEFAULT_REF, "help": "the targets' brain/state in those clones"}),
        ("--identity", dict(req, help="the loop workflow's signing identity (its yaz job anchors the roots; each "
                                      "root's bundle is read from brain/state, .brain/chain/<root>.sigstore.json)")),
        ("--sigstore-python", req))
    add("drill-fixtures", cmd_drill_fixtures,
        ("--referee", dict(req, help="the referee repository's local checkout, pulled after the import")),
        ("--toy", dict(req, help="a local clone of the toy target")),
        ("--toy-ref", {"default": "refs/remotes/origin/main", "help": "the toy's main in that clone"}),
        ("--brain", dict(req, help="a local clone of the brain holding the transfer's brain_sha")),
        ("--catalog", dict(req, help="the operator's private drafts, [{cause, patch}], outside any repository")),
        ("--out", dict(req, help="where the value is written: a new file outside any repository")),
        ("--node-image", dict(req, help="the Node image the toy's tools run in, name:tag@sha256:<digest>")))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (config.ConfigError, ImportErrorStop, gitio.GitError, TreeError, PartError) as exc:
        print(f"stop: {exc}", file=sys.stderr)
        return 2
