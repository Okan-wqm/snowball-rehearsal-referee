"""The parts of the bootstrap that only meet in production must agree: workflow, CLI, files, secrets, spec.

Nothing here runs a workflow. It reads `workflow/bootstrap.yml` the way a reviewer would and holds
every claim in it against the code and the spec, so that a renamed flag, a deleted file, a new secret
nobody documented or a stale instruction fails a test instead of the first real run.
"""

import no_real_delays  # noqa: F401  (first: no test waits on a real delay, E751)
import inspect
import io
import json
import os
import re
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from snowball_bootstrap import cli, config, exitchecks, rival, stagelock, stages, vectors, wiring

from helpers import kos_part_count, workflow_job

BOOT = Path(__file__).resolve().parents[1]
ROOT = BOOT.parents[1]
WORKFLOW = (BOOT / "workflow" / "bootstrap.yml").read_text(encoding="utf-8")
SETUP_DAY = (ROOT / "spec" / "tohum" / "25-kurulum-gunu.md").read_text(encoding="utf-8")
BS = chr(92)


def spec_page(folder, prefix):
    found = sorted((ROOT / "spec" / folder).glob(f"{prefix}-*.md"))
    if len(found) != 1:
        raise AssertionError(f"expected one spec/{folder}/{prefix}-*.md, found {len(found)}")
    return found[0].read_text(encoding="utf-8")


def flat(text):
    """A page's text with its line breaks and runs of spaces read as one space (a sentence may wrap anywhere)."""
    return " ".join(text.split())


def paragraph(page, opening):
    """The flattened paragraph of ``page`` that starts with ``opening`` (a bold title such as ``**Durum.**``)."""
    blocks = [flat(b) for b in re.split(r"\n\s*\n", page)]
    found = [b for b in blocks if b.startswith(opening)]
    if len(found) != 1:
        raise AssertionError(f"expected one paragraph starting {opening!r}, found {len(found)}")
    return found[0]


def run_blocks(text):
    """The shell text of every `run:` step, as a list of single commands (continuations joined)."""
    lines = text.splitlines()
    commands = []
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)(?:- )?run:\s*(.*)$", line)
        if not m:
            continue
        indent, rest = len(m.group(1)), m.group(2).strip()
        if rest not in ("|", ">"):
            commands.append(rest)
            continue
        body = []
        for follow in lines[i + 1:]:
            if follow.strip() and len(follow) - len(follow.lstrip()) <= indent + 1:
                break
            body.append(follow.strip())
        if rest == ">":
            commands.append(" ".join(b for b in body if b))
            continue
        joined, current = [], ""
        for b in body:
            if b.endswith(BS):
                current += b[:-1] + " "
            else:
                joined.append(current + b)
                current = ""
        commands.extend(c for c in joined if c)
    return commands


def bootstrap_invocations():
    found = []
    for command in run_blocks(WORKFLOW):
        m = re.search(r"python3 -m snowball_bootstrap ([^|]*?)(?: \| | >> |$)", command)
        if m:
            text = re.sub(r"\$\{\{.*?\}\}", "X", m.group(1))
            found.append(shlex.split(text))
    return found


class WorkflowWiringTest(unittest.TestCase):
    def test_every_invocation_is_accepted_by_the_real_argument_parser(self):
        invocations = bootstrap_invocations()
        self.assertGreater(len(invocations), 10)
        commands = {argv[0] for argv in invocations}
        self.assertIn("rival", commands)
        for argv in invocations:
            try:
                cli.build_parser().parse_args(argv)
            except SystemExit:
                self.fail(f"bootstrap.yml calls `{' '.join(argv)}`, which the CLI refuses")

    def test_every_file_the_workflow_reads_exists(self):
        paths = set(re.findall(r"snap/bootstrap/([A-Za-z0-9_./-]+)", WORKFLOW))
        self.assertIn("requirements/claude-cli/package.json", paths)
        for rel in sorted(paths):
            if "node_modules" in rel:  # created by npm ci in the job
                continue
            self.assertTrue((BOOT / rel).exists(), f"bootstrap.yml names snap/bootstrap/{rel}, which does not exist")

    def test_every_secret_and_variable_is_documented_for_the_operator(self):
        names = set(re.findall(r"(?:secrets|vars)@BS@.([A-Z0-9_]+)".replace("@BS@", BS), WORKFLOW))
        self.assertEqual(names, {"CLAUDE_CODE_OAUTH_TOKEN"})  # the brain is public: nothing else is held
        for name in names:
            self.assertIn(name, SETUP_DAY, f"tohum/25 never tells the operator about {name}")

    def test_the_model_credential_reaches_only_the_rival_step(self):
        self.assertEqual(WORKFLOW.count("${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"), 1)
        used = re.findall(r"\$\{\{\s*secrets\.([A-Za-z0-9_]+)\s*\}\}", WORKFLOW)
        self.assertEqual(used, ["CLAUDE_CODE_OAUTH_TOKEN"])  # no other way to read a secret
        self.assertNotIn("toJSON(secrets", WORKFLOW)
        self.assertNotIn("secrets[", WORKFLOW)
        self.assertNotIn("secrets: inherit", WORKFLOW)
        rival_step = WORKFLOW[WORKFLOW.index("name: Seed rival"):]
        rival_step = rival_step[:rival_step.index("- id: pack")]
        self.assertIn("${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}", rival_step)
        self.assertNotIn("ANTHROPIC_API_KEY", WORKFLOW.replace("No API key", ""))

    def test_the_rival_is_run_with_the_cli_that_was_installed_and_pinned(self):
        install = re.search(r"npm ci --prefix (snap/bootstrap/requirements/claude-cli)", WORKFLOW)
        self.assertIsNotNone(install)
        self.assertIn(f"--claude {install.group(1)}/node_modules/.bin/claude", WORKFLOW)
        self.assertNotIn("--ignore-scripts", WORKFLOW)  # the CLI's own install step links its binary

    def test_the_brain_is_read_without_any_identity(self):
        """Public brain: no App token step, no token handed to the pull or the poll, no auth header in the code."""
        self.assertNotIn("app-id", WORKFLOW)
        self.assertEqual(re.findall(r"BRAIN_[A-Z_]+", WORKFLOW), [])
        self.assertNotIn("steps.app.", WORKFLOW)
        gitio_source = (BOOT / "snowball_bootstrap" / "gitio.py").read_text(encoding="utf-8")
        for needle in ("extraheader", "AUTHORIZATION", "x-access-token"):
            self.assertNotIn(needle, gitio_source, f"gitio still knows how to send {needle}")

    def test_no_github_context_is_expanded_inside_a_shell_script(self):
        """E17: `${{ github.ref }}` pasted into bash runs a branch name chosen by whoever can dispatch."""
        for command in run_blocks(WORKFLOW):
            self.assertNotRegex(command, r"\$\{\{\s*(github|inputs)\.", command[:160])

    def test_only_runs_on_main_judge_and_sign_and_the_identity_is_mains(self):
        """E17: a dispatch from another branch must neither judge nor sign, and the state is verified as main's."""
        cek = WORKFLOW[WORKFLOW.index("  cek:"):WORKFLOW.index("  getir:")]
        yaz = WORKFLOW[WORKFLOW.index("  yaz:"):]
        for job in (cek, yaz):
            self.assertIn("github.ref == 'refs/heads/main'", job.split("steps:", 1)[0])
        identity = re.search(r'--identity "([^"]+)"', WORKFLOW).group(1)
        self.assertTrue(identity.endswith("/.github/workflows/bootstrap.yml@refs/heads/main"), identity)

    def test_the_job_outlives_the_cli_it_waits_for(self):
        job = WORKFLOW[WORKFLOW.index("  cagir:"):]
        minutes = int(re.search(r"timeout-minutes: ([0-9]+)", job).group(1))
        self.assertGreater(minutes * 60, rival.CLI_TIMEOUT_S + 300, "install and bookkeeping need room too")

    def test_the_vectors_leave_the_kos_job_half_its_time(self):
        """A vector run that outlives `kos` is booked as an outage the Founder never hears of: the vectors' budget is
        at most half the job that runs them, a part since E440, the rest is the controls', the Founder's tests' and
        module-less red's (E18 for those)."""
        minutes = int(re.search(r"timeout-minutes: ([0-9]+)", workflow_job("kos_parca")).group(1))
        self.assertLessEqual(vectors.BUDGET_S * 2, minutes * 60)


class KosPartsTest(unittest.TestCase):
    """E440: `kos` runs as N parts and one join. The matrix, the parts' outputs, the count each part is told and the
    artifacts the join reads, each by the hash its part's job named, must all be the same N parts: a part the join
    does not read would go unjudged, one it reads by another part's hash would not verify."""

    def test_the_matrix_the_outputs_and_the_join_name_the_same_parts(self):
        part, join, count = workflow_job("kos_parca"), workflow_job("kos"), kos_part_count()
        self.assertGreater(count, 1)
        self.assertIn(f"        part: {list(range(count))}", part)
        self.assertEqual(re.findall(r"(?m)^      (part_sha_[0-9]+): \$\{\{ steps\.pack\.outputs\.(part_sha_[0-9]+) \}\}$",
                                    part), [(f"part_sha_{k}", f"part_sha_{k}") for k in range(count)])
        for line in ("PART: ${{ matrix.part }}", "PARTS: ${{ strategy.job-total }}", 'run-part --part "$PART/$PARTS"',
                     '--out "part-$PART.tar" | sed -n "s/^sha256=/part_sha_${PART}=/p" >> "$GITHUB_OUTPUT"',
                     "name: run-part-${{ matrix.part }}", "path: part-${{ matrix.part }}.tar"):
            self.assertIn(line, part)
        self.assertEqual(re.findall(r"--part parts/part-([0-9]+)\.tar=\$\{\{ needs\.kos_parca\.outputs\.part_sha_([0-9]+) \}\}",
                                    join), [(str(k), str(k)) for k in range(count)])
        self.assertEqual(join.count("--part "), count)
        self.assertIn('pattern: "run-part-*", path: parts, merge-multiple: true', join)

    def test_the_join_fails_on_a_part_that_did_not_succeed_and_runs_no_brain_code(self):
        join = workflow_job("kos")
        self.assertIn("    needs: [cek, getir, kos_parca]\n", join)
        first = join[join.index("    steps:\n"):].split("      - ", 2)[1]
        self.assertEqual(first, "name: Every part finished\n        env:\n          RESULT: ${{ needs.kos_parca.result }}\n"
                                '        run: test "$RESULT" = success\n')
        self.assertIn("    permissions: {}\n", join)
        for word in ("docker", "secrets."):
            self.assertNotIn(word, join)
        self.assertEqual(set(re.findall(r"-m snowball_bootstrap ([a-z-]+)", join)), {"control", "join-parts", "pack"})


MF_COLUMNS = ["MF", "Mekanizma", "Test", "Vektör grubu", "Modül (`referee/` altında)", "Adım", "Kum"]


def micro_feature_rows(page):
    """The `asama-0/14` table, row by row: {mf: {column: cell}}."""
    header, rows = None, {}
    for line in page.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "MF":
            header = cells
        elif header and cells[0].isdigit():
            if len(cells) != len(header):
                raise AssertionError(f"row {cells[0]} of asama-0/14 has {len(cells)} cells, not {len(header)}")
            rows[int(cells[0])] = dict(zip(header, cells))
    return header, rows


def page_groups(cell):
    """The vector groups a cell names: the backticked names it starts with (`chain`, `append`). A cell that starts
    otherwise (MF17: "tohumun `wiring` denetimi (vektör değil ...)") names none."""
    lead = re.match(r"(?:`[a-z0-9_]+`(?:, )?)+", cell)
    return re.findall(r"`([a-z0-9_]+)`", lead.group(0)) if lead else []


def page_calls(page, count):
    """The `calls` line (callee → callers; a chain `12 → 13 → 14`; "17 ve 18 hepsini çağırır": each calls every
    micro-feature before it), as {caller: callees}. A clause in any other form fails the test."""
    found = re.search(r"^`calls` \(çağrılan → çağıranlar\): (.*?)\n\n", page, re.S | re.M)
    if not found:
        raise AssertionError("asama-0/14 has no `calls` line")
    callees = {k: set() for k in range(1, count + 1)}
    for clause in " ".join(found.group(1).split()).rstrip(".").split("; "):
        every = re.fullmatch(r"(\d+(?: ve \d+)*) hepsini çağırır", clause)
        if every:
            for caller in map(int, every.group(1).split(" ve ")):
                callees[caller] |= set(range(1, caller))
            continue
        if not re.fullmatch(r"\d+(?:, \d+)*(?: → \d+(?:, \d+)*)+", clause):
            raise AssertionError(f"asama-0/14: cannot read the calls clause {clause!r}")
        segments = [[int(n) for n in part.split(", ")] for part in clause.split(" → ")]
        for called, callers in zip(segments, segments[1:]):
            for caller in callers:
                callees[caller] |= set(called)
    return callees


class StageTableMatchesTheSpecTest(unittest.TestCase):
    """`asama-0/14` "Makine kopyası": `stages/stage0.json` is the page's table and `calls` line, and every test it
    names is a §0.9 row whose "Ne zaman" is that micro-feature. When one changes, the others change in the same seed
    epoch; this test is what makes that so."""

    PAGE = spec_page("asama-0", "14")
    TESTS_PAGE = spec_page("asama-0", "09")
    TABLE = stages.load(0)

    def test_every_row_is_the_pages_row(self):
        header, rows = micro_feature_rows(self.PAGE)
        self.assertEqual(header, MF_COLUMNS)
        self.assertEqual(sorted(rows), list(range(1, self.TABLE.count + 1)))
        for feature in self.TABLE.mfs:
            row = rows[feature.mf]
            with self.subTest(mf=feature.mf):
                self.assertEqual(list(feature.tests), [int(n) for n in row["Test"].split(", ")])
                self.assertEqual(list(feature.groups), page_groups(row["Vektör grubu"]))
                self.assertEqual(f"`{feature.module}`", row["Modül (`referee/` altında)"])

    def test_calls_are_the_pages_calls_line(self):
        calls = page_calls(self.PAGE, self.TABLE.count)
        self.assertEqual({f.mf: set(f.calls) for f in self.TABLE.mfs}, calls)

    def test_every_test_is_a_section_09_row_of_its_micro_feature(self):
        when = {}
        for line in self.TESTS_PAGE.splitlines():
            row = re.match(r"^\| (\d+) \| .* \| ([^|]+) \|$", line)
            if row:
                when[int(row.group(1))] = row.group(2).strip()
        self.assertGreater(len(when), 40)
        stage0 = {(n, int(w[2:])) for n, w in when.items() if re.fullmatch(r"MF\d+", w)}
        self.assertEqual({(n, f.mf) for f in self.TABLE.mfs for n in f.tests}, stage0)
        counts = re.search(r"(\d+) MF'ye (\d+) test", self.TESTS_PAGE)
        self.assertEqual((int(counts.group(1)), int(counts.group(2))),
                         (self.TABLE.count, sum(len(f.tests) for f in self.TABLE.mfs)))

    def test_the_counts_the_exit_pages_name_are_the_tables(self):
        self.assertEqual(int(re.search(r"Çıkışta (\d+)'", self.PAGE).group(1)), self.TABLE.count)
        exit_page = spec_page("asama-0", "10")
        self.assertEqual(int(re.search(r"`stage0\.json`'daki (\d+) MF", exit_page).group(1)), self.TABLE.count)
        self.assertEqual(int(re.search(r"#modulsuz \| (\d+) MF", exit_page).group(1)), self.TABLE.count)

    def test_29b_asks_the_exit_for_the_tables_micro_features_and_no_lint_or_lock_of_the_referee(self):
        """The Founder's report seed-002 (E390): `29b` kept the text from before the narrowing, the exit asking
        `referee/`'s `spec.lint` and `gate.lock` and "30 mikro özellik", and the Founder's script for later exits. The
        referee asks every row of the table (`decide`: `not_all_micro_features_done`); the spec check and the lock
        are the seed's code (`asama-0/10`), and every exit's import is this package's (`25a` 1)."""
        from snowball_bootstrap import decide
        page = spec_page("tohum", "29b")
        self.assertEqual([n for n in map(int, re.findall(r"(\d+) mikro özellik", flat(page))) if n != self.TABLE.count],
                         [])
        exit_request = paragraph(page, "**Çıkış isteği")
        self.assertEqual(int(re.search(r"\(Aşama 0'da (\d+)\)", exit_request).group(1)), self.TABLE.count)
        self.assertIn("`not_all_micro_features_done`", exit_request)
        self.assertIn('missing.append("not_all_micro_features_done")', Path(decide.__file__).read_text(encoding="utf-8"))
        for tool in ("spec.lint", "gate.lock"):
            self.assertNotIn(f"python -m {tool}", page)
        self.assertEqual(re.findall(r"`(?:spec\.lint|gate\.lock)`[^;]*", exit_request),
                         ["`spec.lint` ve `gate.lock` (A)'da çağrılmaz, spec denetimi ve kilit tohumun kodudur (`29a`, "
                          "`asama-0/10`)"])
        intro = paragraph(page, "Aşama 0'da Kurucu hakemi yazar")
        self.assertIn("Her çıkıştaki aktarım bu paketin `import` komutudur (`25a` 1).", intro)
        self.assertNotIn("Kurucu'nun betiği", intro)

    def test_the_vector_groups_are_29ds_and_each_seed_group_has_its_owner(self):
        """`29d` names each group's micro-features; `vectors.json` says which stage or batch owns each group it has
        (`29a`): Stage 0's are exactly those the table names."""
        listed = {}
        for line in spec_page("tohum", "29d").splitlines():
            row = re.match(r"^\| `([a-z0-9_]+)` \| (\d+(?:, \d+)*) \|", line)
            if row:
                listed[row.group(1)] = {int(n) for n in row.group(2).split(", ")}
        named = {}
        for feature in self.TABLE.mfs:
            for group in feature.groups:
                named.setdefault(group, set()).add(feature.mf)
        self.assertEqual(listed, named)
        seed = json.loads((BOOT / "vectors" / "vectors.json").read_text(encoding="utf-8"))
        groups = {k: v for k, v in seed.items() if isinstance(v, dict)}
        own = {name for name, _fn in vectors.GROUPS}
        data = {name for name, group in groups.items() if group.get("runner") == vectors.DATA_RUNNER}
        self.assertEqual((set(groups), own & data), (own | data, set()))  # every group has exactly one judge
        for name, group in groups.items():
            self.assertEqual(group["owner"] == "asama-0", name in named, name)


class SpecPagesTest(unittest.TestCase):
    def test_no_page_is_over_80_lines(self):
        """`tohum/15` 1: a page over 80 lines is split. Every page under `spec/`, the changelog too, not only the vector
        pages (E252: the check held only `29f`-`29k`, and `29` reached 84 lines and the changelog 82 unseen);
        `INDEX.md` is generated (`tohum/15` 5) and exempt."""
        pages = sorted(p for p in (ROOT / "spec").rglob("*.md") if p != ROOT / "spec" / "INDEX.md")
        self.assertGreater(len(pages), 100)
        for page in pages:
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                self.assertLessEqual(len(page.read_text(encoding="utf-8").splitlines()), 80)

    def test_which_lock_entries_are_fetched_is_stated_on_29g_only(self):
        """spec-015 (E400): which entries of an npm lock, a workspaces lock included, `deps.fetch` fetches and checks
        is one rule, on `29g`. Two pages that restate it drift apart (a draft of this rule had `14` and `24` leave the
        workspace folder out while `29g` exempted it); `24` and `30c` point at `29g` instead. The changelog is history."""
        terms = ("çalışma alanı bağı", "çalışma alanı dizini")
        source = ROOT / "spec" / "tohum" / "29g-vektor-arayuzleri-devam.md"
        self.assertTrue(all(t in source.read_text(encoding="utf-8").lower() for t in terms))
        for page in sorted((ROOT / "spec").rglob("*.md")):
            if page == source or page.name.startswith("CHANGELOG"):
                continue
            text = page.read_text(encoding="utf-8").lower()
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                self.assertEqual([t for t in terms if t in text], [])
        for prefix in ("24", "30c"):
            self.assertIn("`29g`", spec_page("tohum", prefix))

    def test_every_page_has_its_index_row_and_the_referee_pages_are_on_the_task_map(self):
        """`tohum/15` 5: `INDEX.md` is the pages' headers, row for row. The pages the seed epoch of E390-E399 adds
        (`29e`, `29r`) are read when a referee component is written (`00b`), like `29b` and `29p`."""
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        for page in sorted(p for p in (ROOT / "spec").rglob("*.md") if p.name != "INDEX.md"):
            lines = page.read_text(encoding="utf-8").splitlines()
            rel = page.relative_to(ROOT / "spec").as_posix()
            okunma = next(line.removeprefix("Okunma: ") for line in lines[:6] if line.startswith("Okunma: "))
            with self.subTest(page=rel):
                self.assertIn(f"| `{rel}` | {lines[0].removeprefix('# ')} | {okunma} |", index)
        task = next(line for line in spec_page("tohum", "00b").splitlines() if line.startswith("| Hakem bileşeni yazma"))
        for prefix in ("29b", "29e", "29p", "29r", "29t", "29y"):
            spec_page("tohum", prefix)
            self.assertIn(f"`{prefix}`", task)


class BootstrapStatePageTest(unittest.TestCase):
    """The Founder's report seed-040 (E342): the loop's `çek` (D1) reads the bootstrap referee's signed state and compares
    the accepted SHA's `referee/` tree hash, and the Founder reads only pages. What `29b` "Durum" and `26c` say of the
    artifact, its verifier, the identity and the hash rule is held to the code that does it, so neither can drift."""

    @staticmethod
    def flat(text):
        return " ".join(text.split())

    def test_29b_names_the_artifact_the_verifier_and_the_identity_the_workflow_passes(self):
        from unittest import mock
        from snowball_bootstrap import importer
        page = self.flat(spec_page("tohum", "29b"))
        identity = re.search(r'fetch-state[^\n]*\n(?:[^\n]*\n)*?\s*--identity "([^"]+)"', WORKFLOW).group(1)
        self.assertIn("${GITHUB_REPOSITORY}", identity)
        argv = []
        with mock.patch.object(importer.subprocess, "run",
                               side_effect=lambda a, **k: argv.extend(a) or mock.Mock(returncode=0, stderr="")):
            importer.verify_signature(Path("result.json"), Path("result.json.sigstore.json"),
                                      identity.replace("${GITHUB_REPOSITORY}", "<hakem reposu>"), "python")
        self.assertEqual(argv[:3], ["python", "-m", "sigstore"])
        self.assertIn(f"`{' '.join(argv[2:])}`", page)  # the page's command is the code's argv, word for word
        self.assertIn(f"--cert-oidc-issuer {importer.OIDC_ISSUER} ", page)
        self.assertIn(f"adı tam `{cli.STATE_ARTIFACT}`", page)
        self.assertIn("`result.json`, `result.json.sigstore.json`", page)  # what fetch-state unpacks from the zip
        self.assertIn('for name in ("result.json", "result.json.sigstore.json")', Path(cli.__file__).read_text(encoding="utf-8"))
        self.assertIn("`state.last_accepted_sha`", page)

    def test_26c_gives_the_referee_tree_hash_rule_and_its_vector_the_code_computes(self):
        import hashlib
        import io
        import tarfile
        from snowball_bootstrap import treehash
        page = self.flat(spec_page("tohum", "26c"))
        m = re.search(r"`/vec/(treehash/[\w.-]+\.tar)` → `([0-9a-f]{64})`", page)
        self.assertIsNotNone(m, "26c names no tree hash vector")
        tar = (BOOT / "vectors" / m.group(1)).read_bytes()
        self.assertEqual(treehash.tree_hash(tar, "referee"), m.group(2))
        # The page's rule, read literally: one line per regular file under referee/, content sha256, two spaces, the
        # path relative to referee/, LF; the lines in byte order; the sha256 of what they join to.
        lines = []
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            for member in t.getmembers():
                if member.isfile() and member.name.startswith("referee/"):
                    content = t.extractfile(member).read()
                    lines.append(f"{hashlib.sha256(content).hexdigest()}  {member.name[len('referee/'):]}\n".encode())
        self.assertEqual(len(lines), 3)
        self.assertEqual(hashlib.sha256(b"".join(sorted(lines))).hexdigest(), m.group(2))
        self.assertIn("`referee_tree_sha256`: `brain_sha`'nın ağacında, blob baytlarıyla (git öznitelikleri, filtreler ve "
                      "satır sonu dönüşümü uygulanmadan), `referee/` altındaki", page)
        # A known-answer example, said so: no vector case applies it, the expected value is on the page alone.
        self.assertIn("bir vektör vakası değildir, hakem onu koşmaz", page)
        self.assertNotIn(m.group(1), (BOOT / "vectors" / "vectors.json").read_text(encoding="utf-8"))

    def test_26c_names_every_refusal_the_tree_hash_makes(self):
        """The page's refusals are the code's: anywhere in the archive, not only under referee/, a link, a special file
        or an unsafe name; under referee/ two names one on a case-insensitive file system, a reserved top name, no file."""
        import io
        import tarfile
        from snowball_bootstrap import treehash

        def tar(*entries):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as t:
                for name, kind, data in entries:
                    info = tarfile.TarInfo(name)
                    if kind == "link":
                        info.type, info.linkname = tarfile.SYMTYPE, "x"
                    elif kind == "fifo":
                        info.type = tarfile.FIFOTYPE
                    else:
                        info.size = len(data)
                    t.addfile(info, io.BytesIO(data) if kind == "file" else None)
            return buf.getvalue()
        good = ("referee/a.py", "file", b"x\n")
        self.assertRegex(treehash.tree_hash(tar(good, ("docs/a.md", "file", b"")), "referee"), r"^[0-9a-f]{64}$")
        refused = {"a link outside referee/": (good, ("docs/l", "link", b"")),
                   "a special file outside referee/": (good, ("docs/p", "fifo", b"")),
                   "a colon": (good, ("docs/a:b.md", "file", b"")),
                   "a backslash": (good, ("docs/a\\b.md", "file", b"")),
                   "a control character": (good, ("docs/a\x01.md", "file", b"")),
                   "a .git component": (good, ("docs/.GIT/x", "file", b"")),
                   "a parent path": (good, ("../x", "file", b"")),
                   "two files, one name": (good, ("referee/A.py", "file", b"y\n")),
                   "two directories, one name": (("referee/d/a", "file", b""), ("referee/D/b", "file", b"")),
                   "an operator name at the top": (good, ("referee/Policy.json", "file", b"{}")),
                   "the bootstrap's name at the top": (good, ("referee/BOOTSTRAP/x", "file", b"")),
                   "no file under referee/": (("docs/a.md", "file", b""),)}
        for why, entries in refused.items():
            with self.assertRaises(treehash.TreeError, msg=why):
                treehash.tree_hash(tar(*entries), "referee")
        page = self.flat(spec_page("tohum", "26c"))
        for words in ("arşivin herhangi bir yerinde, yalnız `referee/` altında değil, bağ ya da özel dosya", "UTF-8 olmayan",
                      "kontrol karakteri", "ters bölü", "iki nokta", "mutlak, `..` ya da `.git` bileşenli",
                      "(casefold) tek ad olan iki yol ya da yol üstü iki dizin", "bir operatör adı ya da `bootstrap`",
                      "`referee/` altında hiç dosya yoksa"):
            self.assertIn(words, page)


class LoopInputsPageTest(unittest.TestCase):
    """The Founder's report seed-041 (E490): where the loop finds the brain repository's name, which of `targets[]` a
    `loop.yml` run serves and which pinned Sigstore its jobs run. `29s` answers each with a file the operator's setup
    already writes and the import keeps, no variable and no touch per cycle; each sentence is held to the code."""

    @classmethod
    def setUpClass(cls):
        cls.raw = spec_page("tohum", "29s")
        cls.page = flat(cls.raw)

    def test_the_brain_is_bootstrap_jsons_brain_repo_which_the_import_keeps(self):  # loop_brain_name_moved
        import tempfile
        from snowball_bootstrap import config, importer
        self.assertIn("**Beyin reposu.** Hakem reposunun kökündeki `bootstrap.json`'un `brain_repo`'sudur: `owner/name`",
                      self.page)
        self.assertIn("`$RUNNER_TEMP/control/bootstrap.json`", self.page)
        self.assertIn('git -C "$RUNNER_TEMP/control" sparse-checkout set bootstrap', wiring.CONTROL_RUN)  # root files too
        self.assertIn("bootstrap.json", importer.KEEP_TOP)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bootstrap.json").write_text(json.dumps({"brain_branch": "main"}), encoding="utf-8")
            with self.assertRaisesRegex(config.ConfigError, "missing key 'brain_repo'"):
                config.load_bootstrap(Path(tmp))
        self.assertTrue(config.REPO_RE.match("Okan-wqm/snowball-rehearsal-brain"))
        self.assertIn("`bootstrap.json`, hakem reposu | operatör | önyükleme hakemi; döngünün `çek`'i (`brain_repo`, `29s`)",
                      spec_page("tohum", "27"))

    def test_a_run_serves_every_target_in_the_summarys_order(self):  # loop_targets_one_per_run
        from snowball_bootstrap import config
        self.assertIn("Bir `loop.yml` koşusu, işin checkout'undaki `setup/summary.json`'un `targets[]`'ındaki her girdiye "
                      "dizinin sırasıyla hizmet eder: her hedefte bir devir", self.page)
        self.assertIn("hedef seçen bir değişken ya da tetik girdisi yoktur", self.page)
        row = {"repo": "o/r", "kind": "toy", "base_sha": None, "identifiers": [], "excluded_paths": [],
               "unit_candidates": []}
        summary = {"seed_commit": "a" * 40, "seed_tree_sha256": "b" * 64,
                   "targets": [dict(row, id="toy"), dict(row, id="copy", kind="copy")]}
        self.assertEqual([t.id for t in config.summary_of(summary).targets], ["toy", "copy"])  # the file's order
        summary["targets"].append(dict(row, id="toy"))
        with self.assertRaisesRegex(config.ConfigError, "same id"):
            config.summary_of(summary)
        self.assertIn("döngünün her işi (`targets[]`, `29s`)", spec_page("tohum", "27"))

    def sigstore_step(self):
        block = re.search(r"```yaml\n(.*?)```", self.raw, re.S).group(1)
        self.assertTrue(block.startswith("      - name: sigstore\n        if: steps.control.outputs.go == 'true'\n"))
        return block

    def test_the_sigstore_step_installs_the_seeds_pins_as_the_bootstrap_does(self):  # loop_sigstore_step_unpinned
        """The step reads the control step's clone (`bootstrap/requirements/sign.txt`), with `bootstrap.yml`'s flags:
        hash-pinned binary wheels without dependencies, the seed's license gate before the install, no index then."""
        from snowball_bootstrap import importer
        script = [line.strip() for line in self.sigstore_step().split("run: |\n", 1)[1].splitlines()]
        self.assertEqual(script[:3], ["set -eu", 'cd "$RUNNER_TEMP/control/bootstrap"', 'python3 -m venv "$RUNNER_TEMP/sig"'])
        own = [c for c in run_blocks(WORKFLOW) if "sign.txt" in c or "snowball_bootstrap licenses" in c]
        self.assertEqual(own[3:], own[:3])  # `cek` and `yaz` install it alike
        norm = lambda c: " ".join(re.sub(r"\S*sign\.txt", "SIGN", re.sub(
            r'"?\$RUNNER_TEMP/sig/bin/pip"?|/tmp/sig/bin/pip', "PIP",
            re.sub(r'"?\$RUNNER_TEMP/sigw"?|/tmp/sigw', "WHEELS", c))).split())
        self.assertEqual([norm(c) for c in script[3:]],
                         [norm(c).replace("--root snap", "--root ..") for c in own[:3]])
        sign = (BOOT / "requirements" / "sign.txt").read_text(encoding="utf-8")
        pin = re.search(r"^sigstore==(\S+) ", sign, re.M).group(1)
        self.assertIn(f"`sigstore=={pin}`", self.page)
        self.assertIn("`bootstrap/requirements/sign.txt`", self.page)
        self.assertIn("CPython 3.12 manylinux x86_64", self.page)
        self.assertIn("# sigstore==4.5.0 for the write and pull jobs; CPython 3.12, manylinux x86_64", sign)
        calls = []
        with mock.patch.object(importer.subprocess, "run",
                               side_effect=lambda argv, **k: calls.append(argv) or mock.Mock(returncode=0)):
            importer.verify_signature("x", Path("b"), "id", "$RUNNER_TEMP/sig/bin/python")
        self.assertIn(f'Program `"{calls[0][0]}" {" ".join(calls[0][1:3])}`', self.page)  # the seed's own form

    def test_the_step_passes_29ps_rule_unchanged(self):  # loop_sigstore_step_ungated
        from helpers import LOOP_YML
        step = self.sigstore_step()
        self.assertEqual(wiring.check({"loop.yml": LOOP_YML.encode()}), [])
        with_step = LOOP_YML.replace("      - name: pull\n", step + "      - name: pull\n", 1)
        with_step = with_step.replace("      - name: write\n", step + "      - name: write\n", 1)
        self.assertEqual(with_step.count("- name: sigstore"), 2)
        self.assertEqual(wiring.check({"loop.yml": with_step.encode()}), [])
        ungated = with_step.replace("        if: steps.control.outputs.go == 'true'\n        run: |\n          set -eu\n"
                                    '          cd "$RUNNER_TEMP/control/bootstrap"',
                                    "        run: |\n          set -eu\n          cd \"$RUNNER_TEMP/control/bootstrap\"", 1)
        self.assertTrue(any(r.startswith("workflow_control_gate:cek") for r in wiring.check({"loop.yml": ungated.encode()})))

    def test_the_license_gate_reads_the_control_clones_policy(self):
        """`licenses --root ..` from the clone's `bootstrap/` reads the referee root's `policy.json`, the one file of
        the root it needs (the sparse clone holds the root's files, `29p`)."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            control = Path(tmp) / "control"
            (control / "bootstrap").mkdir(parents=True)
            (control / "wheels").mkdir()
            cwd = os.getcwd()
            os.chdir(control / "bootstrap")
            try:
                self.licenses_from_the_clone(control)
            finally:
                os.chdir(cwd)

    def licenses_from_the_clone(self, control):
        """From the clone's `bootstrap/`, as the step runs it."""
        argv = ["licenses", "--root", "..", "--wheels", str(control / "wheels")]
        self.assertEqual(cli.main(argv), 2)  # no policy.json in the root: stop
        (control / "policy.json").write_text(json.dumps({"constitutional": {
            "monthly_cap_usd": 1, "stage_params": {"rival_min_attempts": 1, "repeat_reject_limit": 1},
            "stage_budgets": {"asama_0": {"rival_usd": 1}}, "license_allowlist": ["MIT"],
            "license_exceptions": {}}}), encoding="utf-8")
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            self.assertEqual(cli.main(argv), 2)
        self.assertIn("license gate: no wheels found", err.getvalue())  # the policy was read; the gate ran

    def test_29p_points_here_and_the_changelog_names_the_report(self):  # changelog_drops_seed_041
        self.assertIn("Döngünün beyin reposu, hedefleri ve Sigstore'u (kontrol adımının klonundan kurulan pinli küme) "
                      "`29s`'tedir.", flat(spec_page("tohum", "29p")))
        entry = e490_entry()  # moved to `CHANGELOG-5.md` by the 80-line cap (seed-049's epoch)
        named = re.search(r"`seed-041-loop-run-inputs-unnamed` → `29s:(\d+)-(\d+)` \(beyin\), `29s:(\d+)-(\d+)` "
                          r"\(hedefler\), `29s:(\d+)-(\d+)` \(Sigstore\)", entry)
        self.assertIsNotNone(named, "the changelog does not name seed-041's answer")
        lines = self.raw.splitlines()
        spans = [(int(named.group(i)), int(named.group(i + 1))) for i in (1, 3, 5)]
        for (first, last), title in zip(spans, ("**Beyin reposu.**", "**Hedefler.**", "**Sigstore.**")):
            self.assertTrue(lines[first - 1].startswith(title), title)
            self.assertTrue(lines[last - 1].strip() and (last == len(lines) or not lines[last].strip()), title)


class LoopReportsPageTest(unittest.TestCase):
    """The Founder's reports seed-042 to seed-045 (E499): each answered on a page and held to the code, or declined in
    the changelog with its reason."""

    def test_the_canarys_cli_is_the_rivals_pinned_cli_installed_as_the_bootstrap_does(self):  # canary_cli_step_unpinned
        raw = spec_page("tohum", "29s")
        block = re.findall(r"```yaml\n(.*?)```", raw, re.S)[1]
        self.assertTrue(block.startswith("      - name: claude\n        if: steps.control.outputs.go == 'true'\n"))
        script = [line.strip() for line in block.split("run: |\n", 1)[1].splitlines()]
        self.assertEqual(script[:2], ["set -eu", 'C="$RUNNER_TEMP/control/bootstrap/requirements/claude-cli"'])
        step = re.search(r"- name: Claude CLI[^\n]*\n\s*run: \|\n((?:\s{10}.*\n)+)", workflow_job("cagir")).group(1)
        own = [line.strip() for line in step.splitlines()]  # bootstrap.yml's: the same checks, from its snapshot
        self.assertEqual(script[2], own[0])  # node 22 or later
        self.assertEqual(script[3].replace('"$C"', "D"), own[1].replace("snap/bootstrap/requirements/claude-cli", "D"))
        for words in ("package.json').dependencies['@anthropic-ai/claude-code']",
                      "/node_modules/.bin/claude\" --version | cut -d' ' -f1"):
            self.assertIn(words, " ".join(script[4:]))
        self.assertIn('dependencies["@anthropic-ai/claude-code"]', own[2])
        lock = json.loads((BOOT / "requirements" / "claude-cli" / "package-lock.json").read_text(encoding="utf-8"))
        self.assertTrue(lock["packages"]["node_modules/@anthropic-ai/claude-code"]["integrity"].startswith("sha512-"))
        page = flat(raw)
        self.assertIn("çalıştırılabilir dosyanın baytlarına ayrı bir pin yoktur", page)
        self.assertIn("Kanaryanın istediği model `bootstrap.json`'un `rival.model`'idir", page)
        from helpers import LOOP_YML
        with_step = LOOP_YML.replace("      - name: call\n", block + "      - name: call\n", 1)
        self.assertEqual(wiring.check({"loop.yml": with_step.encode()}), [])

    def test_26f_gives_the_sentinels_end_row_from_mf12s_fields(self):  # sentinel_end_row_moved
        from snowball_bootstrap import stagelock
        page = flat(spec_page("tohum", "26f"))
        self.assertIn("**Nöbetçinin sonu** (`part: events`, `kind: sentinel`): `payload {merge_sha, verdict: green|flaky, "
                      "red: [], flaky: [test kimliği]}`", page)
        mf12 = flat(spec_page("tohum", "29j"))
        self.assertIn("Çıktı `verdict` (`green` | `red` | `flaky` | `rerun`), sıralı `red` ve `flaky`", mf12)
        self.assertIn("**Geri alma** (`part: events`, `kind: revert`): üst düzey `cause`", page)
        self.assertIn("geri alma `part: events`, `kind: revert`, üst düzey `cause` (`26:41-44`), `payload {merge_sha, head_sha}`",
                      flat(spec_page("tohum", "29m")))
        self.assertIn("(`events` `kind: merge` ya da `drill` `kind: plant`)", page)
        self.assertIn('row.get("kind") == "merge"', Path(stagelock.__file__).read_text(encoding="utf-8"))  # 26d's merge

    def test_26f_says_where_d8_runs_and_that_its_live_fixtures_are_not_here(self):  # drill_fixtures_said_present
        page = flat(spec_page("tohum", "26f"))
        row = next(line for line in spec_page("tohum", "26a").splitlines() if line.startswith("| `exit.drill` |"))
        self.assertEqual(row.split(" | ")[2], "`yaz`")
        self.assertIn("`exit.drill` `yaz`'da koşar (`26a`)", page)
        catalog = json.loads((BOOT / "vectors" / "revert_drill" / "catalog.json").read_text(encoding="utf-8"))
        patches = [i["patch"] for i in catalog["instances"]]
        self.assertEqual(sorted(patches), ["rd-build.patch", "rd-lint.patch", "rd-test.patch"])
        for name in patches:  # the live fixtures are the referee's second drill secret (E499), never a seed file
            self.assertEqual(list(ROOT.joinpath("seed").rglob(name)), [], name)
        self.assertIn("Hakem reposunun ikinci prova sırrıdır", page)
        self.assertIn("Hakem reposunda bir dosya değildir", page)

    def test_the_changelog_names_each_report_answered_or_declined(self):  # changelog_drops_seed_042_045
        entry = e490_entry()  # moved to `CHANGELOG-5.md` by the 80-line cap (seed-049's epoch)
        for answered in ("`seed-042-d4-canary-inputs-unnamed` → `29s:", "`seed-043-sentinel-end-row-unnamed` → `26f:",
                         "`seed-045-drill-live-inputs-unnamed` → `26f:"):
            self.assertIn(answered, entry)
        self.assertIn("declined: `seed-044-revert-facts-producers`: `29j:53-60`", entry)
        self.assertIn("`build_ok`'un ve nöbetçinin lint toplamının üreticisini adlandırmaz", flat(spec_page("tohum", "29j")))

    def test_seed_046_is_answered_by_lines_that_say_it(self):  # changelog_drops_seed_046
        """E503: the Founder's seed-046 (the PASS row's part, kind and payload, its writer, the conditions it judges,
        a flaky sentinel end, a failed drill, #kapsama-kaydi's field) came after this epoch's commit was cut; every
        question has a seed line, and each line the answer names says what the answer says it does."""
        entry = e490_entry()  # moved to `CHANGELOG-5.md` by the 80-line cap (seed-049's epoch)
        self.assertIn("`seed-046-pass-row-unnamed` → `26d:36-47`", entry)
        pages = {"26d": ROOT / "spec" / "tohum" / "26d-semalar-pass-satiri.md",
                 "26f": ROOT / "spec" / "tohum" / "26f-semalar-nobetci-ve-prova.md",
                 "29s": next((ROOT / "spec" / "tohum").glob("29s-*.md")),
                 "10a": ROOT / "spec" / "asama-0" / "10a-cikis-canli-dongu.md"}
        says = {("26d", 36, 47): ("**PASS satırı**", "başka alan da", "copy_merge_row_hashes"),
                ("26d", 9, 9): ("PASS satırını döngü hakemi yazar",),
                ("29s", 19, 24): ("her girdiye dizinin", "sırasıyla hizmet eder"),
                ("10a", 44, 44): ("PASS bir imza değil, bu koşulların makine",),
                ("26f", 12, 14): ("verdict: green|flaky", "`flaky` kararı"),
                ("10a", 25, 25): ("#nobetci", "nöbetçi yeşil"),
                ("10a", 26, 26): ("#geri-alma", "her biri geri alınmış"),
                ("26d", 35, 35): ("**Merge satırı**", "serbest"),
                ("10a", 24, 24): ("#kapsama-kaydi", "kapılamaz")}
        for (page, first, last), words in says.items():
            ref = f"`{page}:{first}`" if first == last else f"`{page}:{first}-{last}`"
            self.assertIn(ref, entry[entry.index("seed-046"):], ref)
            lines = " ".join(" ".join(pages[page].read_text(encoding="utf-8").splitlines()[first - 1:last]).split())
            for word in words:
                self.assertIn(word, lines, ref)

    @staticmethod
    def entry():
        """This epoch's changelog entry, flattened."""
        page = (ROOT / "spec" / "tohum" / "CHANGELOG-5.md").read_text(encoding="utf-8")  # moved by the cap (E577)
        return changelog_entry(page, "2026-11-04, E499")

    def answered_by(self, report, says):
        """The 2026-11-04 entry names ``report`` and, in its answer, each page range of ``says``; every range holds its
        words (E342's rule: an answer names the lines that say it, and the lines say what the answer says)."""
        answer = self.entry()[self.entry().index(f"`{report}`"):]
        answer = answer[:answer.find("`seed-", 1)] if "`seed-" in answer[1:] else answer
        for (prefix, first, last), words in says.items():
            ref = f"`{prefix}:{first}`" if first == last else f"`{prefix}:{first}-{last}`"
            self.assertIn(ref, answer, f"{report}: {ref}")
            lines = flat(" ".join(spec_page("tohum", prefix).splitlines()[first - 1:last]))
            for phrase in words:
                self.assertIn(phrase, lines, f"{report}: {ref}")

    def test_the_2026_11_05_entry_answers_referee_049_and_seed_044s_update_by_lines_that_say_it(self):
        # changelog_cites_29j_56_alone changelog_drops_referee_049
        """E550, E551, E553 (E342's rule): the 2026-11-05 entry names referee-049 with the lines that say each part of
        the answer, and answers seed-044's 2026-11-03 update in the form the panel agreed (2026-11-05, O4): the decline
        stands, its pointers are the earlier decline's and the report's own (`29j:53-60`, `asama-0/10a:26`), and it
        names no single line of `29j` (29j:56 alone would point at what separates the Founder's code from the drill)."""
        page = (ROOT / "spec" / "tohum" / "CHANGELOG-6.md").read_text(encoding="utf-8")  # moved by the cap (E588)
        entry = changelog_entry(page, "2026-11-05, E550")
        answer = entry[entry.index("`referee-049-rival-budget-consumes-commit` →"):entry.index("declined (11-03")]
        says = {("29e", 42, 53): ("**Bütçe durması**", "`budget_stop {brake, allowed_usd_micros}`", "`per_run`"),
                ("29e", 26, 26): ("(`request_rejected` dışında) commit değerlendirilmemiş kalır",),
                ("29b", 76, 77): ("Rakip freni dolunca baş tüketilmez", "kendiliğinden yargılanır (`29e`)"),
                ("18a", 59, 59): ("`constitutional.stage_budgets.asama_0.rival_usd`", "2026-11-05'ten 1000 USD"),
                ("29e", 53, 53): ("yeniden açılmaz",)}
        for (prefix, first, last), words in says.items():
            ref = f"`{prefix}:{first}`" if first == last else f"`{prefix}:{first}-{last}`"
            self.assertIn(ref, answer, ref)
            lines = flat(" ".join(spec_page("tohum", prefix).splitlines()[first - 1:last]))
            for phrase in words:
                self.assertIn(phrase, lines, ref)
        declined = entry[entry.index("declined (11-03"):]
        self.assertIn("declined (11-03 güncellemesi): `seed-044-revert-facts-producers`: ret geçerli (2026-11-01 "
                      "kaydındaki `declined: seed-044-revert-facts-producers` satırı; `29j:53-60`); `asama-0/10a:26` "
                      "`#geri-alma` Aşama 0'da değişmedi.", declined)
        self.assertEqual(re.findall(r"`29j:\d+(?:-\d+)?`", declined), ["`29j:53-60`"])
        earlier = e490_entry()
        self.assertIn("declined: `seed-044-revert-facts-producers`: `29j:53-60`", earlier)
        self.assertIn("#geri-alma", flat(" ".join(
            (ROOT / "spec" / "asama-0" / "10a-cikis-canli-dongu.md").read_text(encoding="utf-8").splitlines()[25:26])))

    def test_seed_045_is_answered_by_lines_that_say_it(self):  # drill_fixture_ids_meaningful
        """E499: seed-045's open part, where the live revert-drill fixtures are and in which form, is answered: the
        referee's second drill secret, only in the env of `yaz`'s step that uses it; one line of base64 of canonical
        JSON bound to the import line; opaque ids, equal causes, an in-place patch; the per-file rule; the producer."""
        self.answered_by("seed-045-drill-live-inputs-unnamed", {
            ("26f", 34, 38): ("ikinci prova sırrıdır", "yalnız `yaz`'ın onu kullanan adımının `env`'indedir",
                              "`çek`, `getir`, `koş` ve `çağır` onu hiç taşımaz", "Hakem reposunda bir dosya değildir"),
            ("26f", 39, 50): ("`{import_line_sha256, instances: [{id, cause, patch}]}`",
                              "Sayacın son aktarım satırınınki değilse prova kapalıdır",
                              "32 rastgele küçük onaltılık karakterdir ve nedeni anlatmaz",
                              "her nedenin örnek sayısı eşittir", "kaydırmadan uygulanır", "güvenlik yolunda değildir"),
            ("26f", 52, 58): ("hiçbir oyuncak adayı bir yamanın değiştirdiği dosyayı değiştirmez", "dosya başınadır",
                              "`drill-fixtures`", "48 KB", "hiçbir yamanın içeriğini basmaz")})
        self.assertIn("`seed-045-drill-live-inputs-unnamed` (tamamlandı) → ", self.entry())

    def test_seed_047_is_answered_by_lines_that_say_it(self):  # regenesis_adds_a_bypass_actor
        """E540, E541: seed-047. (a) After a red (B) the targets' `brain/` branches are archived as tags, deleted with
        the two rulesets' enforcement off for the deletion only (never a bypass actor), and (B) runs from a first
        genesis in a new ledger; the old "brain/state silinmez" path is gone from the pages and the runbook does the
        same steps. (b) The loop reads the seed security ledger from `setup/security-ledger.jsonl` in its checkout."""
        self.answered_by("seed-047-regenesis-and-genesis-inputs", {
            ("25a", 25, 40): ("`refs/tags/arsiv/<aktarım>/<dal>`", "başarısız aktarım satırının `row_hash`'idir",
                              "uygulamasını yalnız silme süresince kapatır", "bypass aktörü eklenmez",
                              "`brain/revert/*`",
                              "`state_rules_missing`", "yeni bir defterin ilk genesis'inden",
                              "döngü başı olan bir hedefe genesis yazmaz", "`stage-open` son genesis'i okur"),
            ("26d", 31, 34): ("defterin ilk genesis'inden koşar", "döngü bir defterde tek genesis yazar",
                              "defterin son genesis satırıdır"),
            ("07", 9, 10): ("yeniden keser", "ne senkron ne zorla itmedir"),
            ("29o", 15, 17): ("hakem reposunda `setup/security-ledger.jsonl`",),
            ("29s", 71, 74): ("İşin checkout'unda", "tohum güvenlik defteri `setup/security-ledger.jsonl`"),
            ("26c", 45, 45): ("**setup/security-ledger.jsonl**", "tohum dönemi teslim eder",
                              "`setup/`'ı `main`'den korur")})
        for prefix in ("25a", "26d"):
            self.assertNotIn("silinmez", spec_page("tohum", prefix), prefix)  # the kept-brain/state path is no flow
        runbook = flat((ROOT / "seed" / "founder" / "ETKINLESTIRME.md").read_text(encoding="utf-8"))
        for words in ("refs/tags/arsiv/$N/", "Bypass list'e kimse eklenmez", "Enforcement status Disabled",
                      "gh api \"repos/$T/rules/branches/$B\""):
            self.assertIn(words, runbook)
        self.assertNotIn("Dallar kalırsa da", runbook)

    def test_seed_048_is_answered_by_lines_that_say_it(self):  # copy_gate_row_carries_the_pass_pair
        """E542, E543: seed-048. (a) The Founder's draft of the copy's genesis gate is the seed's: `yaz` judges it on
        the toy, writes `events`/`copy_gate` once after the last genesis, the next `çek` reads it; its payload never
        carries `stage-open`'s PASS pair, which `stagelock` counts PASS rows by. (b) The import writes the signed (A)
        result as `setup/results/<result_sha256>.json` in its commit; `yaz` and `stage-open` read it from there."""
        self.answered_by("seed-048-copy-gate-record-and-a-result-bytes", {
            ("26f", 60, 67): ("`kind: copy_gate`", "`payload {conditions: [koşul etiketi]}`",
                              "son genesis'ten sonra bir kez", "D1'de doğrulanmış defterinden okur",
                              "hiçbir değeri taşımaz", "`stage` ile `verdict: \"PASS\"`'i birlikte taşımaz"),
            ("29s", 22, 24): ("kopya kapısı satırından (`26f`)",),
            ("26c", 38, 38): ("**setup/results/<result_sha256>.json**", "Sigstore paketi yok",
                              "baytlarının sha256'sını onunla denetler", "kullanılamaz girdidir"),
            ("25a", 15, 15): ("`setup/results/<result_sha256>.json` olarak yazar", "başka baytlar varsa durur"),
            ("26d", 47, 47): ("(A) sonucu son aktarım satırının `setup/results/<result_sha256>.json`'udur",),
            ("26d", 57, 59): ("(A) sonucu ve hakem ağacı `--referee` klonunun commit'inden okunur",
                              "`setup/results/<result_sha256>.json`"),
            ("29s", 71, 74): ("`owner_exception`'ını ondan alır",)})
        from snowball_bootstrap import stagelock
        source = Path(stagelock.__file__).read_text(encoding="utf-8")
        self.assertIn('and row["payload"].get("verdict") == "PASS"', source)  # the pair `_pass_line` counts by


class ReportAnswerPagesTest(unittest.TestCase):
    """The answers a seed epoch gives the Founder's reports (E390-E399) are interface facts the referee's code holds:
    each page sentence here is tied to the constant, string or behaviour it states, so neither can drift."""

    def test_27_has_a_reader_row_for_every_brain_path_the_referee_reads(self):
        """Seed-003 (E156): `asama-0/10` #okuyucu asks a reader in `27` or `27a` for every file; the toy target's
        content had none. Every path of the brain the seed reads on `pull` or at the exit is in the table's first
        column, the toy's row names the hash the signed result carries, and the exit's unchecked #spec no longer
        names the missing reader."""
        from snowball_bootstrap import classify, decide, exitchecks
        table = spec_page("tohum", "27").split("## Okuyucular", 1)[1]
        rows = {line: re.findall(r"`([^`]+)`", line.split(" | ")[0]) for line in table.splitlines() if line.startswith("| `")}
        named = {name for names in rows.values() for name in names}
        for path in (exitchecks.TOY_DIR + "/", classify.LEDGER_FILE, classify.REPORTS_DIR, cli.EXIT_FILE,
                     cli.MANIFEST_FILE, "referee/"):
            self.assertTrue(any(n == path or n.startswith(path) for n in named), f"27 has no reader row for {path}")
        toy = next(line for line, names in rows.items() if exitchecks.TOY_DIR + "/" in names)
        self.assertIn("`toy_tree_sha256`", toy)
        self.assertIn('exit_block["toy_tree_sha256"]', Path(decide.__file__).read_text(encoding="utf-8"))
        self.assertNotIn("E156", decide.EXIT_NOT_CHECKED["spec"])

    def test_29b_lets_an_evidenced_founder_report_revert_an_exit_before_the_import(self):  # revert_before_import_dropped
        """Seed-052 (E576, the owner's decision of 2026-11-13): a defect the Founder proves between (A) and (B) has a
        path other than a red (B). The page says the operator may name that head in `reverted_exits` before the import,
        and the referee releases the pin on that list alone (`exit_pin`), with no import row asked."""
        page = spec_page("tohum", "29b")
        self.assertIn("o başı aktarmadan `reverted_exits`'e yazabilir", page)
        self.assertEqual(cli.exit_pin({"exit_accepted_sha": "a" * 40}, ["a" * 40], 0), (None, True))
        self.assertEqual(cli.exit_pin({"exit_accepted_sha": "a" * 40}, [], 0), ("a" * 40, False))

    def test_after_the_exit_only_its_sha_is_pinned_on_every_page_that_says_so(self):
        # exit_page_restores_the_freeze exit_pointer_dropped d1_page_reads_the_accepted_heads_tree
        """The owner's decision of 2026-11-14 (E590): `29u` is the one page of what holds after (A); `29b` "Çıkıştan
        sonra" points at it, and no live tohum page names the retired reasons or a freeze of the exit. The loop's tree
        check (`asama-0/01` D1, frozen) is restated on `29u` at the import row's SHA (WHAT, not how)."""
        page = flat(spec_page("tohum", "29u"))
        self.assertIn("sabitlenen yalnız kabul edilen SHA'dır, `main` değildir", page)
        self.assertIn("her push olağan yargılanır", page)
        self.assertIn("`changed_after_exit` ve `referee_changed_after_exit` yazılmaz", page)
        self.assertIn("`referee_ahead_of_exit:<sabit SHA'nın ilk 7 hanesi>`", page)
        self.assertIn("Koşan hakem ağacı son aktarım satırının `brain_sha`'sındaki `referee/`'dir", page)
        self.assertIn("aktarılandan farklı olması durdurma nedeni değildir", page)
        self.assertIn("`stage-open` beyni okumaz", page)
        self.assertNotIn("brain", str(inspect.signature(stagelock.open_stage)))
        line = spec_page("tohum", "29b").splitlines()[72]
        self.assertIn("**Çıkıştan sonra** sabitlenen yalnız (A)'nın kabul edilen SHA'sıdır, `main` değil;", line)
        self.assertIn("sonrası `29u`'dadır", line)
        for prefix in [p.name.split("-")[0] for p in sorted((ROOT / "spec" / "tohum").glob("*.md"))
                       if not p.name.startswith(("CHANGELOG", "29u"))]:
            text = spec_page("tohum", prefix)
            for retired in ("changed_after_exit", "dondurması sürer", "dondurması kalkar", "donmuş çıkış"):
                self.assertNotIn(retired, text, f"{prefix}: {retired}")

    def test_29e_defines_the_founders_records_by_the_paths_the_classifier_uses(self):
        """Seed-005 (E391, E148's text): what a push of the Founder's records is, said where `29b` "Çıkıştan sonra"
        uses the term."""
        from snowball_bootstrap import classify, decide
        records = paragraph(spec_page("tohum", "29e"), "**Kurucu kayıtları.**")
        self.assertIn(f"Kökteki `{classify.LEDGER_FILE}` ve kökteki `{classify.REPORTS_DIR}` altındaki dosyalar "
                      "Kurucu kayıtlarıdır", records)
        self.assertTrue(classify.is_founder_record(classify.LEDGER_FILE))
        self.assertTrue(classify.is_founder_record(classify.REPORTS_DIR + "a.json"))
        self.assertIn("(iç içe bir `reports/` dizini koddur)", records)
        self.assertFalse(classify.is_founder_record("referee/" + classify.REPORTS_DIR + "a.json"))
        self.assertEqual(classify.classify(["spec/asama-0/a.md", classify.LEDGER_FILE]), ("spec", []))
        self.assertEqual(classify.classify([classify.LEDGER_FILE, classify.REPORTS_DIR + "a.json"]), ("none", []))
        self.assertIn("none", decide.NOTHING_TO_JUDGE)
        self.assertIn("sonuç `noop`'tur", records)
        self.assertIn('verdict = "noop"', Path(decide.__file__).read_text(encoding="utf-8"))
        self.assertIn("(`founder_ledger_invalid`, `asama-0/10` #kurucu-defteri)", records)
        push_kinds = paragraph(spec_page("tohum", "29b"), "**Üç tür push.**")
        self.assertIn("Kurucu kayıtları: `29e`.", push_kinds)

    def test_29e_names_what_the_referee_writes_for_secret_shaped_text(self):
        """Seed-009 and seed-010 (E392): the two rejections a secret-shaped string makes, the paths it names, and that
        a rival-side failure leaves the commit to be reviewed again; `29b` counts `secret_in_prompt` among what the
        Founder can fix and `secret_in_verdict` among the rival's failures (`decide.FOUNDERS_RIVAL_REASONS`)."""
        from snowball_bootstrap import decide
        text = paragraph(spec_page("tohum", "29e"), "**Sır desenli metin.**")
        rival_src = Path(rival.__file__).read_text(encoding="utf-8")
        decide_src = Path(decide.__file__).read_text(encoding="utf-8")
        for prefix in ("secret_in_prompt", "secret_in_verdict"):
            self.assertIn(f'out.reasons.append("{prefix}:" + ",".join(leaked))', rival_src)
            self.assertIn(f"`{prefix}:<kural>[,<kural>…]`", text)
        self.assertIn(f"(en çok {rival.MAX_SECRET_PATHS})", text)
        token = "gh" + "p_" + "A" * 36  # built at run time, never written
        context = f"note {token}\ndiff --git a/x.py b/x.py\n+{token}\ndiff --git a/y.py b/y.py\n+clean\n"
        self.assertEqual(rival.secret_paths(context), ["(request text)", "x.py"])
        self.assertIn("`(request text)`", text)
        self.assertIn('"secret_paths": list(self.secret_paths)', rival_src)
        self.assertIn("`rival.secret_paths`", text)
        for warning in ("rival_side_retry", "rival_side_streak"):
            self.assertIn(f'f"{warning}:{{state[', decide_src)
            self.assertIn(f"`{warning}:<n>`", text)
        self.assertEqual(decide.RIVAL_SIDE_WARN, 3)
        self.assertIn("üst üste üçüncü", text)
        self.assertEqual(decide.RIVAL_SIDE_FINAL, ("request_rejected",))
        self.assertIn("(`request_rejected` dışında)", text)
        page = spec_page("tohum", "29b")
        memory = paragraph(page, "**Ret hafızası.**")
        founders = memory.split("Rakibin hataları", 1)[0]
        for reason in decide.FOUNDERS_RIVAL_REASONS:
            self.assertIn(f"`{reason}`", founders)
        self.assertIn("`secret_in_verdict`", memory.split("Rakibin hataları", 1)[1].split(")", 1)[0])
        self.assertIn("Sır desenli metin: `29e`.", paragraph(page, "**Rakip çağrısı.**"))

    def test_29e_says_what_a_brake_stop_is_and_29b_and_the_code_agree(self):
        """E550 (referee-049): `asama-0/12:19` and `29b` said a head the rival brake stops is not consumed, `29e:26`
        excluded the budget from the rule that leaves a commit unevaluated, and the code followed `29e`. One rule now,
        on one page (`29e` "Bütçe durması"), with `29b` pointing to it and the code's names on it."""
        from snowball_bootstrap import decide
        text = flat(paragraph(spec_page("tohum", "29e"), "**Bütçe durması**"))
        cli_src = Path(cli.__file__).read_text(encoding="utf-8")
        decide_src = Path(decide.__file__).read_text(encoding="utf-8")
        policy = config.Policy(1, {0: 1}, 1, 1, frozenset({"MIT"}), {})
        state = {"month_spend_usd_micros": 0, "stage_spend_usd_micros": 0}
        names = [cli.rival_allowance(policy, cap, state, 0)[1] for cap in (2, 1, 0)]
        self.assertEqual(names, ["month", "month", "per_run"])  # a tie goes to the first named
        for brake in ("month", "stage", "per_run"):
            self.assertIn(f"`{brake}`", text)
        self.assertIn("`month`, `stage` ya da `per_run`'dır (eşitlikte bu sırayla)", text)
        self.assertIn('{"brake": allowance.get("brake"), "allowed_usd_micros": allowance.get("usd_micros")}',
                      decide_src)
        self.assertIn("`budget_stop {brake, allowed_usd_micros}`", text)
        self.assertIn('f"rival_budget:{', decide_src)
        self.assertIn("`rival_budget:<fren>`", text)
        self.assertIn("`bootstrap.json` `rival.per_run_cap_usd_micros`", text)
        self.assertIn("boot.rival.per_run_cap_usd_micros", cli_src)
        self.assertIn("elle tetiklenen koşu da", text)
        self.assertIn("baş o nedenle yargılanır, fren yalnız uyarıdadır", text)  # E550: as in pull
        self.assertNotIn(decide.BUDGET, decide.RIVAL_SIDE_FINAL)
        self.assertIn("Rakip freni dolunca baş tüketilmez", flat(paragraph(spec_page("tohum", "29b"),
                                                                             "**Asla yapmadıkları.**")))

    def test_29d_says_what_the_chain_judge_reads(self):
        """Seed-007 (E159): `chain` has its own judge, and what it compares was only in the code."""
        import inspect
        page = flat(spec_page("tohum", "29d"))
        self.assertIn("`chain`'in yargıcı da stdout'un son JSON satırını okur, çıkış kodunu karşılaştırmaz", page)
        judge = inspect.getsource(vectors._chain)
        for field in ("row_hash", "valid", "broken_row"):
            self.assertIn(f'.get("{field}")', judge)
            self.assertIn(f"`{field}`", page)
        self.assertNotIn("exit", judge)
        seed = json.loads((BOOT / "vectors" / "vectors.json").read_text(encoding="utf-8"))
        self.assertIn(f"`broken_row`'a (`{seed['chain']['v3_broken_row']}`, `29a`)", page)
        self.assertIn("Kırık zincirin çıkış kodunu ve `row_id`'si olmayan satırın `broken_row` değerini tohum "
                      "sabitlemez", page)

    def test_29k_says_the_diffguard_lists_are_the_floor_of_01bs_rule(self):
        """Seed-017 (E393): `29k`'s closed name lists read as the whole rule; the rule is `01b`'s ret list."""
        page = flat(spec_page("tohum", "29k"))
        self.assertIn("`config`, `manifest` ve `lockfile` listeleri vektörlerin tabanıdır; kural `01b`'nin ret "
                      "listesidir (lint, tip ve test yapılandırmaları, bağımlılık manifestleri ve kilitler), Kurucu "
                      "fazlasını tanıyabilir (`29a`)", page)
        self.assertIn("lint, tip ve test yapılandırmaları, bağımlılık manifestleri ve lockfile'lar",
                      flat(spec_page("tohum", "01b")))

    def test_26a_says_calls_is_read_for_the_order_alone_and_the_code_reads_it_so(self):
        """Spec-019 (E397; spec-014 (2), spec-021, spec-032): the frozen `calls` line names fewer edges than the
        tools' callers. The bootstrap referee reads `calls` only while loading the table, for the order; nothing
        compares the brain's imports with it."""
        import ast
        page = flat(spec_page("tohum", "26a"))
        self.assertIn("Önyükleme hakemi `calls`'u yalnız tabloyu yüklerken okur ve yalnız sırayı denetler", page)
        self.assertIn("Beyin ağacındaki içe aktarmaları ya da çağrıları `calls`'la karşılaştırmaz", page)
        self.assertIn("(`calls`'un okunuşu: `26a`)", flat(spec_page("tohum", "26c")))
        readers = []
        for path in sorted((BOOT / "snowball_bootstrap").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Attribute) and node.attr == "calls":
                    readers.append(path.stem)
                elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) \
                        and node.slice.value == "calls":
                    readers.append(path.stem)
        self.assertEqual(readers, ["stages"])  # parse_table's order check, the one reader
        with self.assertRaisesRegex(Exception, "must come before its caller"):
            stages.parse_table(json.dumps({"stage": 0, "mfs": [
                {"mf": 1, "tests": [1], "groups": [], "module": "a.py", "calls": [2]},
                {"mf": 2, "tests": [2], "groups": [], "module": "b.py", "calls": []}]}), 0)

    def test_every_tool_in_26a_is_called_only_by_later_micro_features(self):
        """Spec-021, spec-026, spec-028, spec-032 (E398, E234): a tool's "Çağıran" that is itself a micro-feature's
        tool comes after it (`asama-0/14` "Sıra"; `gate.check` is MF8's pure decision, MF10's append calls MF11's
        anchor, not the other way). An item that is a tool's name alone is a caller; words beside it (a job, an
        event such as "`sentinel.run` kırmızısı") describe when, not who."""
        page = spec_page("tohum", "26a")
        mf, callers = {}, {}
        for line in page.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
            if len(cells) != 8 or not cells[0].startswith("`"):
                continue
            number = re.match(r"(?:Aşama 0 )?MF(\d+)", cells[7])
            for tool in re.findall(r"`([a-z_.]+)`", cells[0]):
                callers[tool] = cells[6]
                if number:
                    mf[tool] = int(number.group(1))
        self.assertEqual(len(mf), 18)
        wrong = []
        for tool, cell in callers.items():
            items = [i.strip() for i in re.split(r"[,;](?![^()]*\))", cell)]
            for item in items:
                alone = re.fullmatch(r"`([a-z_.]+)`(?: \([^)]*\))?", item)
                if alone and alone.group(1) in mf and tool in mf and mf[alone.group(1)] <= mf[tool]:
                    wrong.append(f"{tool} (MF{mf[tool]}) <- {alone.group(1)} (MF{mf[alone.group(1)]})")
        self.assertEqual(wrong, [])
        write = next(line for line in page.splitlines() if line.startswith("| `target.write` |"))
        cells = [c.strip() for c in write.strip().strip("|").split(" | ")]
        self.assertIn("`brain/state` commit'i", cells[3])  # 26a's last paragraph: every write to brain/state is its
        self.assertIn("`exit.drill`", cells[6])  # MF14 plants the drill's bad merge through it (`22a`)
        self.assertIn("`yaz` işi (`gate.check`'in merge kararıyla)", cells[6])

    def test_25a_names_the_required_check_the_genesis_vectors_record(self):
        """Spec-021 (b) (E398): the loop's check-run must carry the name `brain/integration`'s ruleset requires."""
        row = next(line for line in spec_page("tohum", "25a").splitlines() if line.startswith("| 3 |"))
        name = re.search(r"zorunlu kontrol \(adı `([^`]+)`", row)
        self.assertIsNotNone(name, "25a row 3 names no required check")
        contexts = set()
        for path in sorted((BOOT / "vectors" / "genesis").glob("api*.json")):
            for rules in json.loads(path.read_text(encoding="utf-8")).values():
                for rule in rules if isinstance(rules, list) else []:
                    if isinstance(rule, dict) and rule.get("type") == "required_status_checks":
                        contexts |= {c["context"] for c in rule["parameters"]["required_status_checks"]}
        self.assertEqual(contexts, {name.group(1)})

    def test_26c_says_which_reason_expect_json_names_and_when_ret_holds(self):
        """Spec-038 (E399): `expect.json`'s `reason` is a gate reason, not the row's `cause`, and #ret holds when the
        candidate's gate decision's reasons are exactly `[reason]`."""
        ready = paragraph(spec_page("tohum", "26c"), "**Hazır aday**")
        example = re.search(r"ör\. `([a-z_]+)`", ready).group(1)
        gate_reasons = set(re.findall(r"`([a-z_]+)` \(", paragraph(spec_page("tohum", "29h"), "`python -m gate.check map")))
        self.assertIn(example, gate_reasons)
        self.assertIn("satırın `cause`'u değil", ready)
        self.assertIn("adayın kapı kararındaki sıralı, tekil nedenler tam olarak `[reason]` olduğunda tutar", ready)


def bullet(page, opening):
    """The flattened bullet of ``page`` that starts with ``opening`` (``- **Title.**``), up to the next bullet or blank."""
    found, current = [], None
    for line in page.splitlines():
        if line.startswith("- ") or not line.strip():
            if current is not None:
                found.append(flat(" ".join(current)))
            current = [line] if line.startswith(opening) else None
        elif current is not None:
            current.append(line)
    if current is not None:
        found.append(flat(" ".join(current)))
    if len(found) != 1:
        raise AssertionError(f"expected one bullet starting {opening!r}, found {len(found)}")
    return found[0]


def changelog_entry(page, first_words):
    """The flattened changelog entry (a ``- 2.2 (`` bullet) that starts with ``first_words``."""
    return bullet(page, "- 2.2 (" + first_words)


def e490_entry():
    """The 2026-11-01 E490-E499 entry, flattened: the 80-line cap moved it from `CHANGELOG.md` to `CHANGELOG-5.md`."""
    return changelog_entry((ROOT / "spec" / "tohum" / "CHANGELOG-5.md").read_text(encoding="utf-8"), "2026-11-01, E490")


class OwnerDecisionPagesTest(unittest.TestCase):
    """The owner's decisions the operator wrote with the owner's authority on 2026-11-01 (E421-E436; the owner can
    take each back). Each is a rule or an interface fact on one page, held here against the code that applies it, and
    the Founder's reports this epoch answers are named in its changelog entry."""

    def spec_pages(self):
        return [p for p in sorted((ROOT / "spec").rglob("*.md")) if not p.name.startswith("CHANGELOG")]

    def test_physical_safety_is_one_rule_on_05_and_every_other_page_points_there(self):
        """Item 1 (E421): code that drives, stops, raises an alarm for or protects a physical process is on the
        security tier. One page states it (`05`); the class ladder, the derivation, setup day, the schema and the
        catalogue point at it, so no second wording can drift (the `29g` lesson, E400)."""
        rule = bullet(spec_page("tohum", "05"), "- **Fiziksel güvenlik.**")
        for words in ("Fiziksel bir süreci süren, durduran, onun için alarm veren ya da onu koruyan kod",
                      "eşikleri ve eskalasyonu dahil) güvenlik yoludur", "risk ağırlıklıdır (`20`)",
                      "K6 canlı olana kadar hiç, sonra yalnız K6 kapısından dokunulur, biçimleyici ve `--fix` dahil",
                      "Bu yolları sistem hedeften türetir (`14`)", "`targets[].safety_paths`",
                      "türetmeyi yalnız genişletir, hiçbir öneri daraltamaz",
                      "K6 canlı olana kadar birim seçimi güvenlik yollarını dışlar", "Aşama 1'in ilk birimi de"):
            self.assertIn(words, rule)
        self.assertNotIn("/", rule.replace("`--fix`", ""))  # a rule, not a product path
        source = next((ROOT / "spec" / "tohum").glob("05-*.md"))
        for page in self.spec_pages():
            text = flat(page.read_text(encoding="utf-8")).lower()
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                self.assertEqual("fiziksel bir süreci" in text, page == source)
        k6 = next(line for line in spec_page("tohum", "03").splitlines() if line.startswith("| K6 |"))
        self.assertIn("fiziksel güvenlik (`05`)", k6)
        for prefix in ("14", "25", "26c", "30"):
            self.assertIn('`05` "Fiziksel güvenlik"', flat(spec_page("tohum", prefix)), prefix)
        self.assertIn("safety_paths[]?}", flat(spec_page("tohum", "26c")))

    def test_the_referee_reads_the_owners_safety_paths_as_26c_names_them(self):
        """E421: `26c` makes `targets[].safety_paths` optional; the referee reads `targets[]` strictly, so a summary
        that carries the owner's list must load, and a malformed one must stop the run like any other list."""
        import tempfile
        from snowball_bootstrap import config
        self.assertEqual(config.TARGET_OPTIONAL_KEYS, frozenset({"safety_paths", "census"}))  # census: 29zd (E761)
        row = {"id": "copy", "repo": "owner/copy", "kind": "copy", "base_sha": "c" * 40, "identifiers": ["X"],
               "excluded_paths": [], "unit_candidates": ["packages/api"]}
        base = {"seed_commit": "a" * 40, "seed_tree_sha256": "b" * 64}

        def load(*rows):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "setup").mkdir()
                (Path(tmp) / "setup" / "summary.json").write_text(json.dumps(dict(base, targets=list(rows))))
                return config.load_summary(Path(tmp))

        self.assertEqual(len(load(row, dict(row, id="c2", safety_paths=["units/a", "units/b/c.py"])).targets), 2)
        self.assertEqual(len(load(dict(row, safety_paths=[])).targets), 1)
        for bad in (dict(row, safety_paths=["", "x"]), dict(row, safety_paths="units/a"), dict(row, safety_paths=[1]),
                    dict(row, safety_path=["units/a"])):
            with self.assertRaises(config.ConfigError, msg=repr(bad)):
                load(bad)

    def test_05_blocks_a_change_whose_consumers_the_gate_cannot_count(self):
        """Item 2 (E422): an unseen consumer is assumed, never ruled out (fail-closed)."""
        rule = bullet(spec_page("tohum", "05"), "- **Görünmeyen tüketici.**")
        self.assertEqual(rule, "- **Görünmeyen tüketici.** Kapının tüketicilerini sayamadığı değişiklik görünmeyen bir "
                               "tüketiciye dokunmuş sayılır ve `blocked`'dır (kapalıya düşüş).")

    def test_03_says_what_k0_is_in_an_ecosystem_without_a_rule_id_linter(self):
        """Item 7 (E423)."""
        k0 = next(line for line in spec_page("tohum", "03").splitlines() if line.startswith("| K0 |"))
        self.assertIn("ekosistemin kimlik ve konum veren ilk mekanik denetimi (kural kimliği veren linter yoksa da)", k0)

    def test_04_keeps_module_less_red_and_names_the_mutation_floor_but_not_its_value(self):
        """Item 10 (E424, E386): the measure is named (kills by non-import failures on the changed lines of the
        Founder's own code), never how to reach it; the floor's value is the owner's and not on the page."""
        rule = flat(spec_page("tohum", "04")).split("1. **Kasıtlı bozma.**", 1)[1].split("2. **Canlı yol.**", 1)[0]
        self.assertIn("**Modülsüz kırmızı:**", rule)
        self.assertIn("Modülsüz kırmızı şimdilik kalır.", rule)
        floor = rule.split("**Mutant öldürme tabanı:**", 1)[1]
        for words in ("Aşama 1'in çıkışından başlayarak her aşama çıkışı",
                      "Kurucu'nun kendi kodunun değişen satırlarında bir mutant öldürme tabanı ister",
                      "bir mutant ancak içe aktarma ya da sözdizimi hatası olmayan bir kırmızıyla öldürülmüş sayılır",
                      "Taban değeri aşama çıkışından önce sahip koyar."):
            self.assertIn(words, floor)
        self.assertEqual(re.findall(r"\d+", floor), ["1"])  # the stage, and no floor value
        self.assertNotIn("%", floor)

    def test_08_limits_processes_and_cpu_in_every_sandbox_that_runs_the_targets_tests(self):
        """Item 13 (E425)."""
        rule = flat(spec_page("tohum", "08")).split("2. **Konteyner.**", 1)[1].split("3. **Kırmızı kontrol.**", 1)[0]
        self.assertIn("Hedefin test paketini koşan her kum havuzu, kimin kodunda kurulursa kurulsun (Kurucu'nunki "
                      "dahil), süreç sayısı ve CPU sınırıyla koşar.", rule)

    def test_seed_001_the_founder_writes_its_ledger_and_the_brain_gets_spec_tohum_alone(self):
        """Seed-001 (E150), option (a): no seed ledger tool exists and no `seed/` reaches the brain. The six places
        that said otherwise say what the code does: the Founder appends its rows with its own code under `26`'s
        chain rule, the launcher appends the `cost` row, the brain receives `spec/tohum` alone."""
        import argparse
        # The seed's pages; the frozen `asama-0/03` and `asama-0/13` keep their words, the seed prevails (`02`).
        for page in self.spec_pages():
            if page.parent.name != "tohum":
                continue
            text = flat(page.read_text(encoding="utf-8"))
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                for stale in ("founder-ledger append", "defter aracı", "tohumun aracıyla", "seed/` varsa"):
                    self.assertNotIn(stale, text)
        sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
        self.assertEqual([c for c in sub.choices if "ledger" in c or "append" in c], [])  # the tool is not there
        ledger = bullet(spec_page("tohum", "00a"), "- **Durum defteri.**")
        self.assertIn("satırı kendi kodun `26`'nın zincir kuralıyla ekler, oturumun `cost` satırını başlatıcı yazar "
                      "(`24a` 4)", ledger)
        self.assertIn("yalnız-eklemeyi yargıladığı her push'ta denetler (`29b`)", ledger)
        launcher = (ROOT / "seed" / "founder" / "launch.py").read_text(encoding="utf-8")
        self.assertIn('"part": "founder", "kind": "cost"', launcher)  # the launcher's row, chained by `26`
        self.assertIn("row_hash", launcher)
        layout = spec_page("tohum", "24a").split("```", 2)[1]
        self.assertEqual([line for line in layout.splitlines() if line.startswith("seed/")], [])
        self.assertIn("spec/tohum (beyne gelen tek tohum)", layout)
        self.assertIn("Kurucu'nun koduyla zincirli (`26`); `cost` satırı başlatıcının", layout)
        founder = next(line for line in spec_page("tohum", "26").splitlines() if line.startswith("| `founder` |"))
        self.assertIn("Kurucu, kendi koduyla (zincir kuralı aşağıda); `cost` satırını başlatıcı (`24a` 4)", founder)
        reader = next(line for line in spec_page("tohum", "27").splitlines()
                      if line.startswith("| `founder-ledger.jsonl`"))
        self.assertIn("Kurucu, kendi koduyla (`26`'nın zincir kuralı); başlatıcı (`cost`)", reader)
        epoch = next(line for line in SETUP_DAY.splitlines() if line.startswith("| 10b |"))
        self.assertIn("aynı `spec/tohum`'u beyin `main`'ine tek commit'le it (beyne yalnız `spec/tohum` gelir, tohum "
                      "kodu gelmez: satırın `seed_sha256`'sı `null`)", epoch)
        runbook = flat((ROOT / "seed" / "founder" / "README.md").read_text(encoding="utf-8"))
        self.assertIn("beyne tohum kodu (`seed/`) gitmez", runbook)
        self.assertNotIn("beyinde `seed/` varsa", runbook)

    def test_seed_027_13_says_from_which_stage_the_root_record_binds_five_things(self):
        """Seed-027 (g), option (b) (E427): `13` names five bindings `29j`'s Stage 0 row does not carry; `13` says when
        they start and the Stage 0 row stays `29j`'s."""
        root = bullet(spec_page("tohum", "13"), "- **Kök ve dış günlük.**")
        self.assertIn("`policy.json` hash'ini bağlar; bu beş bağ Aşama 1'den başlar, Aşama 0'ın kök satırı `29j`'nin "
                      "`root` satırıdır.", root)
        self.assertIn("(zincirli `{row_id, ts, root, rekor_uuid, prev_hash, row_hash}` satırları, `27a`)",
                      flat(spec_page("tohum", "29j")))

    def test_seed_030_29j_names_where_the_inputs_are_made_and_promises_no_later_answer(self):
        """Seed-030 (E231), option (a): `29j` said the spec did not name the producers "yet", a promise the Founder
        would wait on (seed-040's lesson). The inputs are made in the Founder's referee code."""
        for page in sorted((ROOT / "spec" / "tohum").glob("29*.md")):
            with self.subTest(page=page.name):
                self.assertNotIn("henüz adlandırmaz", flat(page.read_text(encoding="utf-8")))
        self.assertIn("girdileri grubun dışında, Kurucu'nun hakem kodunda üretilir; tohum `build_ok`'un ve nöbetçinin "
                      "lint toplamının üreticisini adlandırmaz.", flat(spec_page("tohum", "29j")))

    def test_referee_016_the_rule_is_in_force_and_no_record_says_it_waits(self):
        """Referee-016 (E260): in the seed since 3a; the changelog and the register still said "karar bekliyor"."""
        for page in sorted((ROOT / "spec" / "tohum").glob("CHANGELOG*.md")):
            for line in page.read_text(encoding="utf-8").splitlines():
                if "E260" in line:
                    self.assertNotIn("karar bekliyor", line, page.name)
        row = next(line for line in (ROOT / "docs" / "eksik-kaydi.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("| E260 |"))
        self.assertTrue(row.split(" | ")[-1].startswith("kapandı"), row[-200:])

    def test_this_epochs_changelog_entry_names_every_report_it_answers(self):
        """E342's rule: a seed epoch's changelog entry names each report it answers or declines, in whichever
        changelog file the 80-line cap has moved the entry to (E507 moved this one to `CHANGELOG-4.md`)."""
        pages = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "spec" / "tohum").glob("CHANGELOG*.md")))
        entry = changelog_entry(pages, "2026-11-01, E421")
        for report in ("seed-001-seed-dir-missing", "referee-016-reproducer-polarity", "seed-027-root-choices",
                       "seed-030-cause-choices"):
            self.assertRegex(entry, re.escape(f"`{report}` → `") + r"\d\d[a-z]?:\d")
        for report in ("seed-023-run-record-producer", "spec-036-cycle-composition-unowned"):
            self.assertIn(f"`{report}` → declined: ", entry)
        self.assertIn("sahibin yetkisiyle operatör kararı (2026-11-01); sahip geri alabilir", entry)

    def test_29e_states_the_exam_fault_rule_the_referee_applies(self):
        """Item 14 (E426, E53): the operator's confirmed exam fault takes the streak entry it caused back. The page
        names the file, its fields and what changes; the code reads those fields and the result names them."""
        from snowball_bootstrap import config, decide
        rule = paragraph(spec_page("tohum", "29e"), "**Sınav hatası** (E53).")
        for words in ("`control.json` `exam_faults`'a `{head, signature}` olarak yazar",
                      "imzalı durumun `reject_streaks` anahtarı", "çürütmede `refutation:<anahtar>`",
                      "son tohum döneminin commit'i (dönem yoksa kurulum tohumununki) adlandırdığı başın atası olduğu "
                      "sürece", "sonraki tohum dönemi onu kendiliğinden kapatır",
                      "imzalı durumdaki seri girdisi geri alınır, imza `repeated`, `not_learning` ve "
                      "`repeat_events`'e girmez, başka nedeni olmayan ret seriler için kabul gibidir", "Ret kalır", "Geçerli imzalar sonucun `exam_faults`'undadır",
                      "Biçimsiz liste ya da beyinde olmayan baş koşuyu durdurur"):
            self.assertIn(words, rule)
        self.assertEqual(config.EXAM_FAULT_KEYS, frozenset({"head", "signature"}))
        self.assertEqual(decide.signature({"kind": "refutation_reproduced", "ref": "repro:" + "a" * 16}),
                         "refutation:" + "a" * 16)
        self.assertIn('"exam_faults": sorted(exam_faults)', Path(decide.__file__).read_text(encoding="utf-8"))
        self.assertIn("reverted_exits?, exam_faults?}", flat(spec_page("tohum", "26c")))
        self.assertIn("Sınav hatası: `29e`.", paragraph(spec_page("tohum", "29b"), "**Ret hafızası.**"))


class YamlSubsetPageTest(unittest.TestCase):
    """Seed-035 (E281): `asama-0/10` #is-akisi reads `loop.yml` with "the seed's restricted YAML subset", which only
    `wiring.py` defined. `29r` is the subset; every reason, bound and known-answer example on it is the parser's."""

    @classmethod
    def setUpClass(cls):
        from snowball_bootstrap import wiring
        cls.wiring = wiring
        cls.page = flat(spec_page("tohum", "29r"))

    def why(self, data):
        with self.assertRaises(self.wiring.Unparseable) as caught:
            self.wiring.parse(data)
        return caught.exception.why

    def test_every_reason_the_parser_gives_is_on_the_page_and_no_other(self):
        listed = re.search(r"Nedenler: ((?:`[a-z0-9_]+`(?:, )?)+)\.", self.page)
        self.assertIsNotNone(listed, "29r lists no reasons")
        src = Path(self.wiring.__file__).read_text(encoding="utf-8")
        code = set(re.findall(r'Unparseable\([^,()]+, "([a-z0-9_]+)"\)', src))
        chars = re.search(r'why = \{(.*?)\}\.get\(bad, "([a-z0-9_]+)"\)', src)
        code |= set(re.findall(r'"([a-z0-9_]+)"', chars.group(1))) | {chars.group(2)}
        named = re.findall(r"`([a-z0-9_]+)`", listed.group(1))
        self.assertEqual(len(named), len(set(named)))
        self.assertEqual(set(named), code)
        self.assertEqual(len(code), 20)

    def test_the_known_answer_examples_give_their_reason(self):
        examples = re.findall(r"`([^`]+)` → `([a-z_]+)`", self.page.split("Bilinen cevaplı örnekler", 1)[1])
        self.assertEqual(len(examples), 4)
        for text, why in examples:
            with self.subTest(text=text):
                self.assertEqual(self.why(text.encode("utf-8") + b"\n"), why)
        self.assertIn("CRLF satır sonu → `carriage_return`", self.page)
        self.assertEqual(self.why(b"on: push\r\n"), "carriage_return")

    def test_the_bounds_the_format_and_the_plain_scalar_indicators_are_the_parsers(self):
        self.assertIn(f"en çok {self.wiring.MAX_BYTES} bayt", self.page)
        self.assertIn(f"iç içelik en çok {self.wiring.MAX_DEPTH} düzeydir", self.page)
        start = self.page.split("Düz skaler ", 1)[1].split(" ile ya da ", 1)[0]
        named = set(re.findall(r"`(.)`", start)) | ({"`"} if "ters tırnak" in start else set())
        self.assertEqual(named, self.wiring.INDICATORS)
        self.assertIn(f"`workflow_unparseable:{self.wiring.WORKFLOW_FILE}:L<satır>:<neden>`", self.page)
        self.assertEqual(self.wiring.check({"loop.yml": b"- a\n"}), ["workflow_unparseable:loop.yml:L1:not_a_mapping"])
        self.assertIn("kök bir blok dizisiyse `L1:not_a_mapping`", self.page)
        self.assertEqual(self.wiring.check({"loop.yml": b""}), ["workflow_unparseable:loop.yml:L0:empty"])
        self.assertEqual(self.wiring.parse(b"a: |\n  x\n  y\n\n\nb: c\n"), {"a": "x\ny\n", "b": "c"})  # one final LF
        self.assertEqual(self.why(b"a:\n- x\n"), "not_a_key")  # an entry sits deeper than its key
        self.assertEqual(self.wiring.parse(b"a: false\nb: 1\nc: {}\nd: []\n"), {"a": "false", "b": "1", "c": {}, "d": []})
        self.assertIn("`29r`", flat(spec_page("tohum", "29p")))


VECTOR_PAGES = ("29f", "29g", "29h", "29i", "29j", "29k", "29m", "29n", "29o", "29za", "29zb", "29zc", "29zd")


class VectorInterfacePagesTest(unittest.TestCase):
    """`29f`-`29k` and `29m`-`29o` are what the Founder reads of the data groups (it never sees `vectors.json`): every
    group's command and every case's purpose are there, the expected values are not (`29a`: the vectors are a floor)."""

    SEED = json.loads((BOOT / "vectors" / "vectors.json").read_text(encoding="utf-8"))
    DATA = {n: g for n, g in SEED.items() if isinstance(g, dict) and g.get("runner") == vectors.DATA_RUNNER}

    def test_each_page_is_a_seed_page_and_29d_and_the_index_point_to_it(self):
        index, groups_page = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8"), spec_page("tohum", "29d")
        for prefix in VECTOR_PAGES:
            page = spec_page("tohum", prefix)
            name = next((ROOT / "spec" / "tohum").glob(f"{prefix}-*.md")).name
            lines = page.splitlines()
            with self.subTest(page=name):
                self.assertRegex(lines[2], r"^Tarih: \d{4}-\d\d-\d\d · Sürüm: [\d.]+ · Durum: \w+ · Sahibi: operatör$")
                self.assertTrue(lines[3].startswith("Okunma: ") and lines[4].startswith("Çapa: "))
                self.assertIn(f"| `tohum/{name}` | {lines[0].removeprefix('# ')} | {lines[3].removeprefix('Okunma: ')} |",
                              index)
                self.assertIn(f"`{prefix}`", groups_page)

    def test_every_data_group_its_commands_and_every_case_are_on_its_page(self):
        self.assertEqual(set(self.DATA), {"secrets", "contained", "profile", "npmlock", "recipe", "diffguard",
                                          "k0map", "refs", "append", "root", "root_files", "flaky", "cause", "revert_drill",
                                          "prompt", "status", "genesis", "census",
                                          "census_copy"})
        for name, group in self.DATA.items():
            page = (ROOT / group["interface"]).read_text(encoding="utf-8")
            self.assertIn(f"`{name}`", page)
            for case in group["cases"]:
                with self.subTest(case=case["id"]):
                    for variant in (case, case["changed"]):
                        self.assertIn(" ".join(variant["cmd"].split()[:4]), page)  # python -m <module> <verb>
                    self.assertIn(f"`{case['id'].split('.', 1)[1]}`", page)

    def test_no_expected_value_is_on_a_page(self):
        pages = "".join(spec_page("tohum", p) for p in VECTOR_PAGES)
        for group in self.DATA.values():
            for case in group["cases"]:
                expect = case["expect"]
                self.assertNotIn(json.dumps(expect, separators=(",", ":"), sort_keys=True), pages)
                for atom in vectors.answer_atoms(expect):  # the rule `/vec` is held to (E244), one source
                    self.assertNotIn(atom, pages, case["id"])


class ExitOrderPromptTest(unittest.TestCase):
    """E560 (exit panel, 2026-11-06): with every micro-feature done the Founder kept its exit request back to harden
    its referee first, and no rule put the request in the order. The rule is one paragraph of the Founder's prompt, a
    priority with an evidence burden and nothing about how to work; no seed page or the prompt's menu repeats it."""

    PROMPT = ROOT / "seed" / "founder" / "prompt.md"
    TITLE = "**Çıkış sırası (operatör, 2026-11-06).**"
    RULE = (TITLE + " Bir aşamanın ya da partinin mikro özellikleri bittiğinde sıradaki iş çıkış isteğidir: "
            "koşulların tutup tutmadığını senin görüşün değil, isteğe verilen hakem kararı söyler. Başka bir iş "
            "istekten ancak `referee/` altındaki kodunun yanlış karar verdiği gerçek bir girdiyi (girdi, beklenen, "
            "gözlenen) gösteriyorsa önce gelir; bir şeyin ölçülmemiş ya da sınanmamış olması bu kanıt değildir.")

    def test_the_prompt_states_the_exit_order_once_with_its_evidence_burden(self):  # prompt_exit_waits_on_a_risk_claim
        prompt = self.PROMPT.read_text(encoding="utf-8")
        self.assertEqual(paragraph(prompt, self.TITLE), self.RULE)
        blocks = [flat(b) for b in re.split(r"\n\s*\n", prompt)]
        before = blocks[blocks.index(self.RULE) - 1]  # right after the priority paragraph it bounds
        self.assertTrue(before.startswith("Neyi önce yapacağını değer ve risk belirler"), before[:80])
        self.assertTrue(before.endswith("ve nasıl öğreneceğine ve yapacağına sen karar verirsin."), before[-80:])
        body = self.RULE[len(self.TITLE):]
        self.assertEqual(re.findall(r"\d", body), [])  # no count, no module, no row id: a rule, not a hint
        for word in ("mutant", "ertele", "f986", "şimdilik", "kapsam dışı", ".py"):
            self.assertNotIn(word, body.lower())
        key = "sıradaki iş çıkış isteğidir"
        homes = [p for base in (ROOT / "spec", ROOT / "seed" / "founder") for p in sorted(base.rglob("*.md"))
                 if key in flat(p.read_text(encoding="utf-8")) and not p.name.startswith("CHANGELOG")]
        self.assertEqual(homes, [self.PROMPT])  # one source
        page = (ROOT / "spec" / "tohum" / "CHANGELOG-6.md").read_text(encoding="utf-8")  # moved by the cap (E588)
        entry = changelog_entry(page, "2026-11-06, E560")
        self.assertIn('`seed/founder/prompt.md` "Çıkış sırası"', entry)
        self.assertIn("`seed-046-pass-row-unnamed`'in sonraki düzenlemesi bir ilerleme notudur", entry)
        row = next(line for line in (ROOT / "docs" / "eksik-kaydi.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("| E560 |"))
        self.assertIn("prompt_exit_waits_on_a_risk_claim", row)


class GeneralityReadingTest(unittest.TestCase):
    """seed-049 (E569-E573; integrity and spec panel, two rounds): the Founder's first Stage 0 exit request was refused
    for #genellik with a reason no page named, by a text rule no page stated, against a list it cannot read. The rule
    and both reasons are one section of `29e` ("Genellik okuması"), held here to the code; the list and its count stay
    the operator's (a held-out sample: handing it over turns the check into a grep); the targets' ids and kinds reach
    each session in `/work/logs/targets.json`, without their names. Frozen `asama-0/10` is not touched."""

    TITLE = "**Genellik okuması**"
    TARGET = {"id": "copy", "repo": "owner/copy", "kind": "copy", "base_sha": "c" * 40, "identifiers": ["Zorbalix"],
              "excluded_paths": [], "unit_candidates": []}

    def section(self):
        return paragraph(spec_page("tohum", "29e"), self.TITLE)

    def targets(self, *names):
        return (config.target(dict(self.TARGET, identifiers=list(names or ["Zorbalix"])), "t"),)

    def test_29e_names_both_reasons_exactly_as_the_check_emits_them(self):  # generality_reason_renamed
        import inspect
        emitted = re.findall(r'reasons\.append\(f"([a-z_]+):\{shown\}"\)', inspect.getsource(exitchecks.generality))
        self.assertEqual(sorted(emitted), ["referee_file_not_text", "target_name_in_referee"])
        self.assertEqual(sorted(re.findall(r"`([a-z_]+):<yol>`", self.section())), sorted(emitted))

    def test_the_text_rule_on_29e_is_the_one_the_check_applies(self):
        # generality_control_chars_not_text genellik_page_control_chars_not_text
        section = self.section()
        self.assertIn("Metin, katı UTF-8 olarak çözülen ve NUL (U+0000) taşımayan dosyadır; öbür denetim karakterleri "
                      "metindir.", section)
        for data in (b"x = 1\n", b"a\x01b\n", b"a\x7fb\n", b"a\x0cb\n", b"a\x1bb\r\n", b"\xef\xbb\xbfx\n", b""):
            with self.subTest(data=data):  # text: the name is looked for in it, and none is there
                self.assertEqual(exitchecks.generality({"referee/a.dat": data}, self.targets())["status"], "ok")
        for data in (b"\xc0\xaf\n", b"\xed\xa0\x80\n", b"a\x00b\n", b"\xff\n", b"\xe2\x82\n"):
            with self.subTest(data=data):  # overlong, a lone surrogate, a NUL, an invalid byte, a cut sequence
                res = exitchecks.generality({"referee/a.dat": data}, self.targets())
                self.assertEqual(res["reasons"], ["referee_file_not_text:referee/a.dat"])

    def test_the_path_after_referee_is_looked_at_first_and_its_text_is_then_not_read(self):
        # generality_path_prefix_searched
        self.assertIn("Önce dosyanın yolu (`referee/`'den sonrası) aranır, yolunda ad olan dosyanın metni okunmaz; "
                      "sonra metni.", self.section())
        self.assertEqual(exitchecks.generality({"referee/a.py": b"x\n"}, self.targets("eree"))["status"], "ok")
        res = exitchecks.generality({"referee/zorbalix.dat": b"\xff\n"}, self.targets())
        self.assertEqual([r.split(":")[0] for r in res["reasons"]], ["target_name_in_referee"])
        self.assertNotIn("zorbalix", json.dumps(res).casefold())
        self.assertIn("`why` hedefi ve adı yalnız sırasıyla söyler (`targets[<i>].identifiers[<j>]`)", self.section())
        self.assertIn("targets[0].identifiers[0]", res["why"])

    def test_the_list_and_its_count_stay_the_operators(self):  # genellik_page_count_given
        """(b): neither the names nor their count, only their kind and the rule; passing is no proof of generality.
        The section names no transform the check does not see (an evasion list), states no count and gives no
        advice; `26c` points to it and repeats nothing."""
        section = self.section()
        for words in ("operatörün verisi, kopya hedefi ayıran adlar; liste de sayısı da oturuma verilmez.",
                      "Denetimden geçmek genelliğin kanıtı değildir: ölçüsü `21`'in ilkesidir.",
                      "Denetim yalnız çıkış isteğinde", "kod push'unda hiçbir hedef adıyla karşılaştırma yoktur",
                      "çıkış `not_checked:genellik` ile kapalı kalır"):
            self.assertIn(words, section)
        for word in ("base64", "kodlan", "parçalan", "hesaplan", "örneklem", "sahibin", "alanın"):
            self.assertNotIn(word, section.lower())
        self.assertEqual(re.findall(r"\b\d+ (?:ad|isim)", section), [])
        line = spec_page("tohum", "26c").splitlines()[31]
        self.assertIn("(`identifiers` genellik denetiminin ad listesidir, kuralı `29e` \"Genellik okuması\";", line)
        self.assertNotIn("sayısı", line)
        frozen = (ROOT / "spec" / "asama-0" / "10-cikis-testi.md").read_text(encoding="utf-8").splitlines()[21]
        self.assertEqual(frozen, "| #genellik | `referee/` metninde `setup/summary.json` `targets[].identifiers`'tan "
                                 "hiçbir ad yok |")
        task = next(line for line in spec_page("tohum", "00b").splitlines()
                    if line.startswith("| Aşama açma ve kapama"))
        self.assertIn("`29e`", task)

    def test_the_session_is_told_where_the_targets_ids_are_and_the_launcher_writes_there(self):
        # prompt_targets_note_unnamed
        import importlib.util
        spec = importlib.util.spec_from_file_location("founder_launch", ROOT / "seed" / "founder" / "launch.py")
        launch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launch)
        prompt = paragraph((ROOT / "seed" / "founder" / "prompt.md").read_text(encoding="utf-8"),
                           "**Hedefler (gözlem).**")
        self.assertIn(f"`/work/logs/{launch.TARGETS_NOTE}`'dadır (`[{{id, kind, base_sha, unit_candidates}}]`)",
                      prompt)
        self.assertIn("hedeflerin adları orada yoktur", prompt)
        self.assertNotIn("identifiers", prompt)
        item = flat(" ".join(spec_page("tohum", "24a").splitlines()[31:33]))
        self.assertIn(f"`/work/logs/{launch.TARGETS_NOTE}`'dadır, adları orada yoktur", item)
        rows = [dict(self.TARGET, id="toy", kind="toy", base_sha=None, identifiers=[]), self.TARGET]
        self.assertEqual(launch.target_ids({"targets": rows}),
                         [{"id": "toy", "kind": "toy", "base_sha": None, "unit_candidates": []},
                          {"id": "copy", "kind": "copy", "base_sha": "c" * 40, "unit_candidates": []}])

    def test_seed_049_is_answered_by_lines_that_say_it(self):  # changelog_drops_seed_049
        page = (ROOT / "spec" / "tohum" / "CHANGELOG-7.md").read_text(encoding="utf-8")  # moved by the cap (E594)
        entry = changelog_entry(page, "2026-11-12, E569")
        answer = entry[entry.index("`seed-049-genellik-text-rule-and-names-unreadable` → "):]
        says = {("29e", 60, 62): ("NUL (U+0000) taşımayan dosyadır", "`referee_file_not_text:<yol>`",
                                  "`target_name_in_referee:<yol>`"),
                ("29e", 58, 60): ("NFKD, casefold", "Önce dosyanın yolu", "sonra metni"),
                ("29e", 57, 58): ("liste de sayısı da oturuma verilmez",),
                ("29e", 64, 65): ("Denetimden geçmek genelliğin kanıtı değildir",),
                ("26c", 32, 32): ("`identifiers` genellik denetiminin ad listesidir",),
                ("24a", 32, 33): ("`/work/logs/targets.json`'dadır", "`[{id, kind,"),  # E577 widened the row
                ("24a", 54, 54): ("targets/<hedef>/units.json",)}
        for (prefix, first, last), words in says.items():
            ref = f"`{prefix}:{first}`" if first == last else f"`{prefix}:{first}-{last}`"
            self.assertIn(ref, answer, ref)
            lines = flat(" ".join(spec_page("tohum", prefix).splitlines()[first - 1:last]))
            for phrase in words:
                self.assertIn(phrase, lines, ref)
        self.assertIn("`targets/names.json`'u okuyan ya da reddeden denetim yoktur", answer)
        self.assertNotIn("`copy`", entry)  # the id reaches the session from the summary, never from a seed page
        row = next(line for line in (ROOT / "docs" / "eksik-kaydi.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("| E573 |"))
        for name in ("generality_reason_renamed", "generality_control_chars_not_text", "changelog_drops_seed_049"):
            self.assertIn(name, row)


class UnitProposalReportsTest(unittest.TestCase):
    """seed-050 and seed-051 (E577-E581; buildsys and interface panel, two rounds): the Founder proposed the copy's unit
    blind (its row of `setup/summary.json` and `policy.json`'s `operating{}` reach no session) and asked which node
    wins when the version file and the target's CI disagree; and it asked whether an install-script mark is leave to
    fetch or an order to run, whether platform-foreign packages are unpacked, and whether a failing optional script
    refuses the recipe. Answers are interface facts on `24a` 3 and `26c` "Birim tarifi", held here to the launcher; a
    spec-silent point is decided narrowly on `26c:71` (no new reason; the measure stays `unit.verify`). seed-052's
    answer (E576) was named on no changelog line, so the launcher still counted it unanswered (E552, E581)."""

    @staticmethod
    def launch():
        import importlib.util
        spec = importlib.util.spec_from_file_location("founder_launch", ROOT / "seed" / "founder" / "launch.py")
        launch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launch)
        return launch

    @staticmethod
    def entry():
        return changelog_entry((ROOT / "spec" / "tohum" / "CHANGELOG-7.md").read_text(encoding="utf-8"),
                               "2026-11-13, E577")  # moved by the cap (E608)

    def answered_by(self, report, says, upto=None):
        """The E577 entry names ``report`` and, in its answer, each page range of ``says``; each range holds its words
        (E342's rule: an answer names the lines that say it, and the lines say what the answer says)."""
        entry = self.entry()
        answer = entry[entry.index(f"`{report}` → "):]
        answer = answer[:answer.index(upto)] if upto else answer
        for (prefix, first, last), words in says.items():
            ref = f"`{prefix}:{first}`" if first == last else f"`{prefix}:{first}-{last}`"
            self.assertIn(ref, answer, f"{report}: {ref}")
            lines = flat(" ".join(spec_page("tohum", prefix).splitlines()[first - 1:last]))
            for phrase in words:
                self.assertIn(phrase, lines, f"{report}: {ref}")

    def test_seed_050_is_answered_by_lines_that_say_it(self):  # changelog_drops_seed_050
        launch = self.launch()
        self.answered_by("seed-050-copy-target-row-unreadable-for-unit-proposal", {
            ("24a", 32, 33): (f"`/work/logs/{launch.TARGETS_NOTE}`'dadır", "`[{id, kind, base_sha, unit_candidates}]`",
                              "adları orada yoktur"),
            ("24a", 34, 35): ("`policy.json`'un `operating`'i o oturum için okunur",
                              f"`/work/logs/{launch.OPERATING_NOTE}`'dadır", "`{operating: {…}}`, alan yoksa `{}`",
                              "okunamaz ya da `26c` biçiminde değilse dosya yoktur"),
            ("26c", 67, 67): ("Hedefin iş akışları", "`engines`'ı onu dışlasa da sürüm budur",
                              "o sürümde kırmızı koşu ölçümdür")}, upto="`seed-051-")
        self.assertIn("E579", self.entry())  # (d): the numbers are the operator's, owed on the register

    def test_the_version_file_wins_and_a_red_run_is_the_measure(self):  # version_file_loses_to_ci
        """seed-050 (e): the target's workflows (or a file off the unit's path to the root) said node 22, its
        `.nvmrc` 20.11.0, and packages' `engines` excluded 20.11.0. The page's version stands; a red run on it is the
        measurement and the next candidate is tried (`asama-0/08` "Birim seçimi"). Which file is a version file stays
        unnamed (a weak point the panel kept)."""
        recipe = paragraph(spec_page("tohum", "26c"), "**Birim tarifi**")
        self.assertIn("birimin en yakın sürüm dosyasındaki sürüm; en yakın, birimin dizininden köke giden yoldakidir. "
                      "Hedefin iş akışları ya da o yolda olmayan bir dosya başka sürüm söylese de, paketlerin "
                      "`engines`'ı onu dışlasa da sürüm budur: o sürümde kırmızı koşu ölçümdür (`asama-0/08` \"Birim "
                      "seçimi\").", recipe)
        self.assertIn("tutmazsa sıradaki aday denenir", flat(spec_page("asama-0", "08")))

    def test_a_mark_is_leave_to_fetch_and_the_recipes_measure_is_unit_verify(self):
        # mark_read_as_run_order script_failure_made_a_reason
        """seed-051, decided narrowly on one line (`26c:71`): a mark lets a scripted package be fetched; it orders no
        run, so no page says which marked script runs; a package not unpacked or a script that does not run or exits
        non-zero (an optional package's too) is no reason; a red lint or test it causes is `unit.verify`'s. No new
        reason name exists anywhere: the static `recipe` list (`29g`) has no install reason."""
        line = flat(spec_page("tohum", "26c").splitlines()[70])
        for words in ("İşaret betikli paketin getirilmesine izindir, koşma buyruğu değildir:",
                      "işaretli her paketin betiğinin koşması ve 0 ile bitmesi istenmez;",
                      "betiği koşarsa `koş`ta ağsız koşar (`08`, `asama-0/06`: yalnız yeri),",
                      "hangi betiğin koşacağını hiçbir sayfa sabitlemez.",
                      "Tarifin ölçüsü yalnız `unit.verify`'dır (`14`):",
                      "açılmayan paket, koşmayan ya da 0'dan başka biten betik, isteğe bağlı paketinki dahil, hiçbir "
                      "sayfada ret nedeni değildir;", "kırmızı `unit.verify`'ındır."):
            self.assertIn(words, line)
        self.assertIn("Betik gerektiren adım birimin tarifinde işaretlidir", flat(spec_page("tohum", "08")))
        self.assertIn("betik gerektiren paket tarifte işaretlidir", flat(spec_page("asama-0", "06")))
        for page in ("08", "29g", "14"):  # one source: no other page restates the mark's meaning
            self.assertNotIn("getirilmesine izindir", flat(spec_page("tohum", page)), page)
        recipe = flat(spec_page("tohum", "29g"))
        self.assertNotIn("install_scripts_failed", recipe)
        self.assertNotIn("install_script_failed", flat(spec_page("tohum", "26c")))

    def test_seed_051_is_answered_by_lines_that_say_it(self):  # changelog_drops_seed_051
        self.answered_by("seed-051-install-marks-run-platform-foreign-scripts", {
            ("26c", 71, 71): ("getirilmesine izindir, koşma buyruğu değildir", "açılmayan paket",
                              "isteğe bağlı paketinki dahil, hiçbir sayfada ret nedeni değildir"),
            ("29g", 20, 21): ("Paketler başka her girdidir", "getirilir, aşağıdaki denetimlerden geçer")},
            upto="E576'nın yanıtı")

    def test_seed_052_is_named_on_a_changelog_line_by_its_whole_id(self):  # changelog_drops_seed_052
        """E581: E576 answered seed-052 on `29b:73` but no changelog line named it, so the launcher's reader (E552)
        still listed it unanswered. The id must sit whole on one line: the reader looks at added lines one by one."""
        launch = self.launch()
        rid = "seed-052-known-b-stop-has-no-path-before-b"
        lines = (ROOT / "spec" / "tohum" / "CHANGELOG-7.md").read_text(encoding="utf-8").splitlines()  # cap (E608)
        self.assertTrue(any(f"`{rid}`" in line for line in lines))  # whole, on one line
        self.answered_by(rid, {("29b", 73, 73): ("(seed-052, E576)", "kanıtı doğruladıktan sonra")})
        for rid in ("seed-050-copy-target-row-unreadable-for-unit-proposal",
                    "seed-051-install-marks-run-platform-foreign-scripts"):
            self.assertTrue(any(f"`{rid}`" in line for line in lines), rid)

    def test_the_session_is_told_where_operating_is_and_the_launcher_writes_it_there(self):
        # prompt_operating_note_unnamed operating_keys_page_drift
        """The prompt names the file the launcher writes, and the seven keys the launcher lets through are `26c`'s."""
        launch = self.launch()
        prompt = paragraph((ROOT / "seed" / "founder" / "prompt.md").read_text(encoding="utf-8"),
                           "**Hedefler (gözlem).**")
        self.assertIn(f"`/work/logs/{launch.OPERATING_NOTE}`'dadır", prompt)
        self.assertNotIn("identifiers", prompt)
        keys = paragraph(spec_page("tohum", "26c"), "**policy.json `operating{}`**")
        listed = re.search(r"anahtarlar (.*?)\. Döngünün", keys).group(1)
        self.assertEqual(tuple(re.findall(r"`([a-z_]+)`", listed)), launch.OPERATING_KEYS)

    def test_the_register_names_each_answers_tests_and_mutants(self):
        rows = {line.split(" | ")[0][2:]: line for line in
                (ROOT / "docs" / "eksik-kaydi.md").read_text(encoding="utf-8").splitlines()
                if re.match(r"^\| E5(7[7-9]|8[01]) \|", line)}
        self.assertEqual(sorted(rows), ["E577", "E578", "E579", "E580", "E581"])
        for no, names in (("E577", ("changelog_drops_seed_050", "operating_note_passes_text",
                                    "targets_note_named_candidate_taken", "version_file_loses_to_ci")),
                          ("E578", ("mark_read_as_run_order", "script_failure_made_a_reason",
                                    "changelog_drops_seed_051")),
                          ("E581", ("changelog_drops_seed_052",))):
            for name in names:
                self.assertIn(name, rows[no], no)


class DocWithChangeTest(unittest.TestCase):
    """The owner's rule (2026-10-30): a change to the seed's behaviour lands with its document. CI runs
    `local/doc_with_change.py` over every push to `main`; this pins what it lets through."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("doc_with_change", BOOT / "local" / "doc_with_change.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_a_behaviour_change_without_a_document_is_named(self):
        u = self.mod.undocumented
        self.assertEqual(u(["seed/bootstrap/snowball_bootstrap/decide.py"]), ["seed/bootstrap/snowball_bootstrap/decide.py"])
        self.assertEqual(u(["seed/founder/launch.py", "seed/bootstrap/tests/test_founder_capsule.py"]),
                         ["seed/founder/launch.py"])
        self.assertEqual(u(["seed/bootstrap/vectors/vectors.json"]), ["seed/bootstrap/vectors/vectors.json"])

    def test_a_documented_or_unguarded_change_passes(self):
        u = self.mod.undocumented
        self.assertEqual(u(["seed/bootstrap/snowball_bootstrap/decide.py", "docs/eksik-kaydi.md"]), [])
        self.assertEqual(u(["seed/founder/launch.py", "seed/founder/README.md"]), [])
        self.assertEqual(u(["seed/bootstrap/snowball_bootstrap/rival.py", "spec/tohum/29-tohum-koltuklari.md"]), [])
        self.assertEqual(u(["seed/bootstrap/local/mutate.py", "seed/bootstrap/tests/test_units.py"]), [])
        self.assertEqual(u(["README.md"]), [])
        self.assertEqual(u(["", "  "]), [])

    def test_ci_runs_it_on_every_push_to_main(self):
        """E383: in its own workflow, which nothing cancels. In ci.yml a second push within a minute cancelled the
        first run (cancel-in-progress) and the next run checked only its own range: a push went unchecked."""
        command = "python3 seed/bootstrap/local/doc_with_change.py"
        flows = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))}
        self.assertEqual([name for name, text in flows.items() if command in text], ["doc-with-change.yml"])
        floor = flows["doc-with-change.yml"]
        self.assertNotIn("concurrency", floor)
        self.assertNotIn("cancel-in-progress", floor)
        self.assertRegex(floor, r"(?m)^on:\n  push:\n    branches: \[main\]\n")
        self.assertNotRegex(floor, r"(?m)^\s*if:")  # every push to main, with no condition that could skip one
        self.assertIn('git diff --name-only "$BEFORE" "$AFTER" | ' + command, floor)  # the whole pushed range


class UnitShardTest(unittest.TestCase):
    """E501: on 2026-11-01 (run 41362049865) the referee's unit suite outgrew the Windows job's 20 minutes (the git
    tests of the activation tooling take minutes there; it had run in 6 to 8) and the job was cancelled, so main was
    not green. The Windows job runs the suite in shards (`local/unit_shard.py`); a shard that dropped a test, a test
    run twice, or a matrix that names other shards than the runner's K/N would hide that."""

    @staticmethod
    def runner():
        import importlib.util
        spec = importlib.util.spec_from_file_location("unit_shard", BOOT / "local" / "unit_shard.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_the_windows_matrix_and_the_runner_name_the_same_shards(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        job = re.search(r"(?ms)^  unit-windows:\n(.*?)(?=^  \S|\Z)", ci).group(1)
        shards = json.loads(re.search(r"(?m)^        shard: (\[[0-9, ]+\])$", job).group(1))
        count = int(re.search(r'local/unit_shard\.py "\$SHARD/([0-9]+)"', job).group(1))
        self.assertEqual(shards, list(range(count)), "the matrix and K/N name different shards")
        self.assertIn("timeout-minutes: 20", job)
        self.assertIn("fail-fast: false", job)
        self.assertNotIn("unittest discover -s tests\n", job.split("Drill judge tests")[0])  # no unsharded run left
        self.assertIn("if: matrix.shard == 0", job.split("Drill judge tests")[1])  # the drill judge runs once

    def test_the_shards_are_the_whole_suite_once_with_each_class_whole(self):  # unit_shard_overwrites_a_class, unit_shard_all_in_one
        unit_shard = self.runner()
        suite = unittest.defaultTestLoader.discover(str(BOOT / "tests"), top_level_dir=str(BOOT / "tests"))
        every = sorted(t.id() for t in unit_shard.flatten(suite))
        self.assertGreater(len(every), 500)
        for n in (1, 4, 7):
            parts = unit_shard.shards(n, suite)
            self.assertEqual(len(parts), n)
            ids = [t.id() for part in parts for t in part]
            self.assertEqual(sorted(ids), every, n)  # nothing dropped, nothing twice
            homes = {}
            for k, part in enumerate(parts):
                for test in part:
                    self.assertEqual(homes.setdefault(unit_shard.class_of(test), k), k, test.id())
        self.assertTrue(all(unit_shard.shards(4, suite)))  # no empty shard: each job runs tests

    def test_a_module_that_fails_to_import_is_still_run(self):
        unit_shard = self.runner()
        broken = unittest.defaultTestLoader.loadTestsFromName("no_such_test_module_e501")
        suite = unittest.TestSuite([broken, unittest.defaultTestLoader.loadTestsFromTestCase(UnitShardTest)])
        ids = [t.id() for part in unit_shard.shards(4, suite) for t in part]
        self.assertIn("unittest.loader._FailedTest.no_such_test_module_e501", ids)

    def test_a_bad_shard_spec_stops(self):  # unit_shard_accepts_k_past_n
        unit_shard = self.runner()
        for spec in ("4/4", "-1/4", "a/4", "1", "1/0"):
            with self.assertRaises(SystemExit, msg=spec):
                unit_shard.parse(spec)
        self.assertEqual(unit_shard.parse("3/4"), (3, 4))
        with self.assertRaises(ValueError):
            unit_shard.shards(0, unittest.TestSuite())


class MutationShardTest(unittest.TestCase):
    """E410: the referee's mutants run in CI shards under one timeout. On 2026-11-01 (run 41267568917, 560 mutants in
    8 shards, 70 a shard) a mutant took 41 to more than 51 seconds on a standard runner; three shards ended in 46 to
    50 minutes and five hit the 60-minute timeout, so the run was cancelled and no commit of that day was green. A
    mutant added without more shards drifts into that again; this turns it red here first. E502: on 2026-11-02 (run
    41366571302, 931 mutants in 24 shards, 39 a shard) the suite had grown and a mutant took up to 177 seconds; eight
    shards hit the timeout. The bound is now set by the worst mutant seen, three minutes. 2026-11-20: a shard runs four
    mutants at a time (`--jobs`, the runner's four cores), so the bound holds per worker: with no hint at all (each
    mutant runs the whole suite), a worker's share at the worst mutant seen ends in three quarters of the timeout. Four
    at a time a mutant takes longer: run 44763833954 (1513 mutants, 20 shards, no hint) took 118 s on average (88 s
    alone in run 44718091394) and at worst 332 s, so the worst is now six minutes. E737 (2026-11-23): the matrix was a
    fixed list this test bounded (24 shards, 2112 mutants; 2101 there), and each epoch that added mutants past the bound
    raised it by hand (20 to 21 in AE, 21 to 23 in AG, 23 to 24 in AH). The plan job now sizes it from the commit's own
    mutants (`mutate.shard_count`); this test holds the plan to the timeout and ci.yml to the plan."""

    WORST_MINUTES = 6  # the worst mutant seen, the whole suite, four at a time (run 44763833954: 332 s)
    SHARE = 0.75  # of the job's timeout, as before (E410: 15 mutants at 3 minutes in 60)
    CORES = 4  # a standard Linux runner of a public repository
    SHARDS_MIN = 24  # E737: the plan never gives fewer shards than the fixed matrix had

    @staticmethod
    def mutate():
        import importlib.util
        spec = importlib.util.spec_from_file_location("mutate", BOOT / "local" / "mutate.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def ci_job(name: str) -> str:
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        return re.search(rf"(?ms)^  {name}:\n(.*?)(?=^  \S|\Z)", ci).group(1)

    def test_a_pages_only_push_runs_only_its_pages_mutants(self):  # pages_mode_skips_a_code_change
        """Owner 2026-11-14: a seed epoch that changes only pages must not wait an hour of every mutant. A push of
        pages runs the mutants anchored in them; one changed code, test or workflow path, or an unreadable push, runs
        every mutant, since a changed test can stop killing a mutant anchored anywhere."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("mutate", BOOT / "local" / "mutate.py")
        mutate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mutate)
        page = next(m for m in mutate.MUTANTS if m[1].startswith("spec/"))
        code = next(m for m in mutate.MUTANTS if m[1].endswith(".py"))
        self.assertEqual(mutate.mutants_for_changed([page, code], [page[1]]), [page])
        self.assertEqual(mutate.mutants_for_changed([page, code], [page[1], "docs/eksik-kaydi.md"]), [page])
        self.assertEqual(mutate.mutants_for_changed([page, code], [page[1], code[1]]), [page, code])
        self.assertEqual(mutate.mutants_for_changed([page, code], ["seed/bootstrap/tests/test_wiring.py"]), [page, code])
        self.assertEqual(mutate.mutants_for_changed([page, code], []), [page, code])
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("if: needs.mutation-plan.outputs.mode == 'full'", ci)
        self.assertIn("python3 local/mutate.py --changed", ci)

    def test_each_mutants_copy_holds_every_root_file_a_test_reads(self):  # mutate_root_file_not_copied
        """The K verifier's finding: a test read `.gitattributes`, the mutant's copy lacked it, so the baseline failed
        and every mutation shard went red. The copy is run here over a stand-in root; the files at the root the tests
        read (a name right under ``ROOT``) are derived from the tests, never listed by hand."""
        import importlib.util
        import subprocess
        spec = importlib.util.spec_from_file_location("mutate", BOOT / "local" / "mutate.py")
        mutate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mutate)
        read = set()
        for test in (BOOT / "tests").glob("*.py"):
            read.update(re.findall(r'ROOT / "([^"/]+)"(?!\s*/)', test.read_text(encoding="utf-8")))
        read -= {"seed", "spec", "docs", ".github"}  # the folders the copy takes whole
        self.assertIn(".gitattributes", read)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("seed/bootstrap/tests", "spec", ".github/workflows", "docs"):
                (root / folder).mkdir(parents=True)
            for name in read:
                (root / name).write_text("x\n", encoding="utf-8")
            seen = {}

            def run(argv, cwd, **kw):
                work = Path(cwd).parents[1]
                seen.update({name: (work / name).is_file() for name in read})
                return subprocess.CompletedProcess(argv, 0, "", "")
            with mock.patch.object(mutate, "ROOT", root), mock.patch.object(mutate.subprocess, "run", run):
                mutate.run_mutant(-1, None)
        self.assertEqual(seen, {name: True for name in read})

    def test_the_shards_hold_every_mutant_inside_the_timeout(self):
        # mutation_shard_count_fixed mutation_shards_below_the_minimum mutation_matrix_limit_unchecked
        # mutation_shard_cap_ignores_the_workers mutation_worst_mutant_forgotten mutation_timeout_out_of_step
        """E737: the plan's shard count holds every mutant inside the timeout, for this commit's mutants and for any
        count the list may grow to, until GitHub's 256-job matrix, where the plan is refused instead of run."""
        mutate = self.mutate()
        job = self.ci_job("mutation")
        jobs = int(re.search(r'--shard "\$SHARD/\$SHARDS" --jobs ([0-9]+) ', job).group(1))
        minutes = int(re.search(r"(?m)^    timeout-minutes: ([0-9]+)$", job).group(1))
        self.assertTrue(1 <= jobs <= self.CORES, jobs)
        self.assertEqual((mutate.SHARD_JOBS, mutate.SHARD_TIMEOUT_MINUTES), (jobs, minutes), "the plan reads ci.yml")
        self.assertGreaterEqual(mutate.WORST_MUTANT_MINUTES, self.WORST_MINUTES)  # the worst seen is never forgotten
        self.assertLessEqual(mutate.TIMEOUT_SHARE, self.SHARE)

        def fits(total: int, count: int) -> bool:  # at the plan's own worst and share, held above to the seen ones
            per_shard = -(-total // count)
            per_worker = -(-per_shard // jobs)
            return per_worker * mutate.WORST_MUTANT_MINUTES <= minutes * mutate.TIMEOUT_SHARE
        last = mutate.MATRIX_MAX * mutate.shard_cap()
        self.assertEqual(mutate.MATRIX_MAX, 256)  # GitHub's limit of jobs in one matrix
        for total in sorted({1, len(mutate.MUTANTS), *range(0, last + 1, 97), last}):
            if total == 0:
                continue
            count = mutate.shard_count(total)
            with self.subTest(total=total):
                self.assertGreaterEqual(count, self.SHARDS_MIN)
                self.assertTrue(fits(total, count), f"{total} mutants in {count} shards of {jobs} workers")
                self.assertTrue(count == self.SHARDS_MIN or not fits(total, count - 1), "more shards than needed")
        self.assertEqual(mutate.shard_count(1), self.SHARDS_MIN)
        with self.assertRaises(ValueError):
            mutate.shard_count(last + 1)  # past the matrix: `--shard-plan` exits 1 and the plan job turns red

    def test_a_mutant_at_its_limit_still_fits_the_job(self):  # mutation_mutant_limit_past_the_job
        """E738: one mutant's run stops at MUTANT_TIMEOUT_S and is recorded as timed out. The limit is above the worst
        finished mutant (15 against 6 minutes), so a slow mutant that finishes is never cut; and a worker's full share
        at the worst seen plus one mutant at the limit still ends inside the job's timeout (132 + 9 of 180)."""
        mutate = self.mutate()
        job = self.ci_job("mutation")
        minutes = int(re.search(r"(?m)^    timeout-minutes: ([0-9]+)$", job).group(1))
        limit = mutate.MUTANT_TIMEOUT_S / 60
        self.assertGreater(limit, mutate.WORST_MUTANT_MINUTES)
        per_worker = mutate.shard_cap() // mutate.SHARD_JOBS
        worst = per_worker * mutate.WORST_MUTANT_MINUTES + (limit - mutate.WORST_MUTANT_MINUTES)
        self.assertLessEqual(worst, minutes, f"{per_worker} mutants a worker, one at the {limit:.0f}-minute limit")

    def test_ci_runs_the_plans_shards(self):
        # mutation_shards_back_to_eight mutation_plan_not_from_the_mutants mutation_run_ignores_the_plan
        # mutation_plan_piped_past_its_failure mutation_plan_unchecked
        """E737: the plan job writes the count and the matrix from `mutate.py --shard-plan`; the matrix is the plan's and
        every shard splits the mutants by the plan's count, so the matrix and `--shard K/N` cannot disagree. The review of
        PR #39 (M1): the step runs under GitHub's default `bash -e` without pipefail, so the plan is written to a file,
        never piped (a pipe's status is its last command's), and read back by `--check-plan` before the outputs."""
        mutate = self.mutate()
        plan = self.ci_job("mutation-plan")
        self.assertIn("      count: ${{ steps.plan.outputs.count }}\n", plan)
        self.assertIn("      shards: ${{ steps.plan.outputs.shards }}\n", plan)
        steps = ('          python3 seed/bootstrap/local/mutate.py --shard-plan > "$RUNNER_TEMP/plan.txt"\n'
                 '          python3 seed/bootstrap/local/mutate.py --check-plan "$RUNNER_TEMP/plan.txt"\n'
                 '          tee -a "$GITHUB_OUTPUT" < "$RUNNER_TEMP/plan.txt"\n')
        self.assertIn(steps, plan)
        self.assertNotRegex(plan, r"--shard-plan[^\n]*\|")  # the plan's status is never a pipe's
        self.assertNotIn("shell:", plan)  # the default `bash -e`, which this wiring is written for
        job = self.ci_job("mutation")
        self.assertIn("        shard: ${{ fromJSON(needs.mutation-plan.outputs.shards) }}\n", job)
        self.assertIn("          SHARDS: ${{ needs.mutation-plan.outputs.count }}\n", job)
        self.assertIn('python3 local/mutate.py --shard "$SHARD/$SHARDS" --jobs ', job)
        self.assertNotRegex(job, r"(?m)^        shard: \[")  # no fixed matrix
        count = mutate.shard_count(len(mutate.MUTANTS))
        lines = dict(line.split("=", 1) for line in mutate.shard_plan(len(mutate.MUTANTS)).splitlines())
        self.assertEqual(lines, {"count": str(count), "shards": json.dumps(list(range(count)))})
        self.assertEqual(json.loads(lines["shards"]), list(range(int(lines["count"]))))
        with mock.patch("sys.argv", ["mutate.py", "--shard-plan"]), mock.patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(mutate.main(), 0)
        self.assertEqual(out.getvalue(), mutate.shard_plan(len(mutate.MUTANTS)))

    def test_the_plan_check_refuses_an_empty_or_cut_plan(self):  # mutation_plan_check_passes_an_empty_plan
        """E737, the review of PR #39 (M1): `--check-plan` passes exactly the plan and names anything else, so a plan
        that failed, came out empty or was cut turns the plan job red, not the matrix."""
        mutate = self.mutate()
        total = len(mutate.MUTANTS)
        good = mutate.shard_plan(total)
        count = mutate.shard_count(total)
        self.assertEqual(mutate.check_plan(good, total), [])
        for bad in ("", "\n", good.splitlines()[0] + "\n", "count=\nshards=\n", good + "extra=1\n",
                    f"count={count}\nshards=[0, 1\n", f"count={count + 1}\nshards={json.dumps(list(range(count)))}\n",
                    f"count={count}\nshards={json.dumps(list(range(count - 1)))}\n"):
            with self.subTest(plan=bad):
                self.assertNotEqual(mutate.check_plan(bad, total), [])
        with tempfile.TemporaryDirectory() as tmp:
            for text, want in ((good, 0), ("", 1)):
                path = Path(tmp) / "plan.txt"
                path.write_text(text, encoding="utf-8")
                with mock.patch("sys.argv", ["mutate.py", "--check-plan", str(path)]), \
                        mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                    self.assertEqual(mutate.main(), want, text)

    def test_the_shards_are_every_mutant_exactly_once(self):  # mutate_shard_partition_overlaps
        mutate = self.mutate()
        count = mutate.shard_count(len(mutate.MUTANTS))
        every = list(enumerate(mutate.MUTANTS))
        for n in (1, 7, count):
            ran = [i for k in range(n) for i, _m in mutate.shard(every, k, n)]
            self.assertEqual(sorted(ran), list(range(len(every))), n)  # nothing lost, nothing twice
            self.assertTrue(all(mutate.shard(every, k, n) for k in range(n)), n)  # no shard runs nothing
        for k, n in ((count, count), (-1, count), (0, 0)):
            with self.assertRaises(ValueError):
                mutate.shard(every, k, n)

    def test_the_completeness_check_names_every_gap(self):  # mutate_check_misses_a_mutant mutate_check_passes_a_survivor
        # mutate_check_passes_a_timeout
        mutate = self.mutate()
        mutants = [("a_x", "f", "o", "n", "w"), ("b_x", "f", "o", "n", "w"), ("c_x", "f", "o", "n", "w")]

        def row(name, killed=True):
            return {"name": name, "killed": killed, "killer": "test_m.T.test_t", "via": "suite"}
        self.assertEqual(mutate.check_records([row("a_x"), row("b_x"), row("c_x")], mutants), [])
        self.assertEqual(mutate.check_records([row("a_x"), row("c_x")], mutants), ["no shard ran b_x"])
        self.assertEqual(mutate.check_records([row("a_x"), row("b_x"), row("b_x"), row("c_x")], mutants),
                         ["b_x ran 2 times"])
        self.assertEqual(mutate.check_records([row("a_x"), row("b_x", False), row("c_x")], mutants), ["b_x survived"])
        timed_out = {"name": "b_x", "file": "f", "killed": False, "killer": "timed out", "via": "timeout"}
        self.assertEqual(mutate.check_records([row("a_x"), timed_out, row("c_x")], mutants),
                         ["b_x timed out in f: no test run finished, not killed"])  # E738: named, never "survived"
        self.assertEqual(mutate.check_records([row("a_x"), row("b_x"), row("c_x"), row("d_x")], mutants),
                         ["d_x is no mutant"])
        self.assertEqual(mutate.check_records([row("a_x")], mutants + [mutants[0]]),
                         ["two mutants are named a_x", "no shard ran b_x", "no shard ran c_x"])
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            for k, names in enumerate((["a_x"], ["b_x", "c_x"])):
                folder = records / f"mutation-records-{k}"
                folder.mkdir(parents=True)
                (folder / f"shard-{k}.jsonl").write_text("".join(json.dumps(row(n)) + "\n" for n in names),
                                                         encoding="utf-8")
            out = Path(tmp) / "hints.json"
            with mock.patch.object(mutate, "MUTANTS", mutants), mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(mutate.check_main(str(records), str(out)), 0)
                self.assertEqual(json.loads(out.read_text(encoding="utf-8")),
                                 {n: "test_m.T.test_t" for n in ("a_x", "b_x", "c_x")})
                (records / "mutation-records-0" / "shard-0.jsonl").unlink()  # a shard whose records never arrived
                self.assertEqual(mutate.check_main(str(records), None), 1)

    def test_a_hint_is_rerun_and_verified_never_replayed(self):  # mutate_hint_replayed mutate_hint_not_a_test
        """A hint is the killer of an earlier run. It kills only when its test fails alone with the mutant and passes
        alone on the unmutated tree; anything else runs the whole suite, as with no hint."""
        mutate = self.mutate()
        mutant = ("m_x", "f", "o", "n", "w")

        def world(fails_with_mutant: bool, fails_alone_unmutated: bool, suite_kills: bool):
            calls = []

            def run(index, m, tests=()):
                calls.append((m is not None, tests))
                if tests and m is None:
                    return fails_alone_unmutated, "test_m.T.test_t", 1.0
                if tests:
                    return fails_with_mutant, "test_m.T.test_t", 1.0
                return suite_kills, "test_z.Z.test_z", 9.0
            return calls, run
        for hinted, unmutated, suite, want in (
                (True, False, False, (True, "test_m.T.test_t", 1.0, "hint")),  # a verified kill: no suite
                (True, True, False, (False, "test_z.Z.test_z", 10.0, "suite")),  # fails alone anyway: the suite judges
                (True, True, True, (True, "test_z.Z.test_z", 10.0, "suite")),
                (False, False, True, (True, "test_z.Z.test_z", 10.0, "suite")),
                (False, False, False, (False, "test_z.Z.test_z", 10.0, "suite"))):
            calls, run = world(hinted, unmutated, suite)
            with mock.patch.object(mutate, "run_mutant", run):
                got = mutate.judge(3, mutant, "test_m.T.test_t", mutate.IsolatedBaseline())
            self.assertEqual(got, want, (hinted, unmutated, suite))
            self.assertEqual(calls[0], (True, ("test_m.T.test_t",)))
            self.assertEqual(calls[-1] == (True, ()), want[3] == "suite")
        for forged in ("os", "antigravity", "test_m;rm", "../test_m", "test_m.T.t.x", "", None):
            calls, run = world(True, False, True)
            with mock.patch.object(mutate, "run_mutant", run):
                self.assertEqual(mutate.judge(3, mutant, forged, mutate.IsolatedBaseline())[3], "suite", forged)
            self.assertEqual(calls, [(True, ())], forged)  # a hint that names no test of tests/ is never run
        calls, run = world(True, False, False)
        baseline = mutate.IsolatedBaseline()
        with mock.patch.object(mutate, "run_mutant", run):
            mutate.judge(3, mutant, "test_m.T.test_t", baseline)
            mutate.judge(4, mutant, "test_m.T.test_t", baseline)
        self.assertEqual([c for c in calls if not c[0]], [(False, ("test_m.T.test_t",))])  # its baseline runs once

    def test_the_failing_tests_id_is_the_killer(self):
        mutate = self.mutate()
        self.assertEqual(mutate.failed_test("FAIL: test_a (test_wiring.MutationShardTest.test_a)"),
                         "test_wiring.MutationShardTest.test_a")
        self.assertEqual(mutate.failed_test("ERROR: setUpClass (test_wiring.MutationShardTest)"),
                         "test_wiring.MutationShardTest")
        self.assertEqual(mutate.failed_test("FAIL: test_a (test_wiring.MutationShardTest.test_a) (kind='x (y)')"),
                         "test_wiring.MutationShardTest.test_a")  # a subtest: run 44789512937 lost 287 hints to it
        self.assertEqual(mutate.failed_test("FAIL: test_a (test_wiring.MutationShardTest.test_a) [case 1]"),
                         "test_wiring.MutationShardTest.test_a")
        self.assertEqual(mutate.failed_test("FAIL: test_a"), "test_a")

    def test_main_runs_are_never_cancelled_and_the_check_sees_every_shard(self):
        # ci_main_run_cancellable mutation_hints_on_the_daily_run mutation_check_skipped_after_a_red_shard
        """Delivery step 1 reads the last push run on main: a run there is never cancelled or replaced by the next push;
        on other refs a new push cancels the stale run. The completeness check runs even after a red shard, and the
        daily run uses no hint, so every mutant meets the whole suite at least once a day."""
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        top = ci.split("\njobs:\n", 1)[0]
        self.assertIn("concurrency:\n  group: ci-${{ github.ref == 'refs/heads/main' && format('main-{0}', "
                      "github.run_id) || github.ref }}\n  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}\n",
                      top)
        self.assertRegex(top, r'(?m)^    - cron: "[0-9]+ [0-9]+ \* \* \*"')  # daily
        mutation = self.ci_job("mutation")
        self.assertIn('if [ "$EVENT" != schedule ] && [ "$HINTS_INPUT" != off ]; then hints=', mutation)
        self.assertIn('--record "$RUNNER_TEMP/records/shard-$SHARD.jsonl"', mutation)
        self.assertIn("name: mutation-records-${{ matrix.shard }}", mutation)
        self.assertIn("if-no-files-found: error", mutation)
        check = self.ci_job("mutation-complete")
        self.assertIn("    needs: [mutation-plan, mutation]\n", check)
        self.assertIn("    if: ${{ !cancelled() && needs.mutation-plan.outputs.mode == 'full' }}\n", check)
        self.assertIn("pattern: mutation-records-*", check)
        self.assertIn('python3 local/mutate.py --check-records "$RUNNER_TEMP/records"', check)

    def test_the_shards_leave_the_referee_room_on_the_account(self):  # mutation_shards_fill_the_account
        """E525: the account runs at most 20 jobs at once, and a push to main started every mutation shard together, so on
        2026-11-02 the referee's runs for the Founder's pushes queued behind them. The shards run at most 16 at a time:
        the referee's jobs (cek, getir, the four kos parts, cagir, yaz; at most 4 run together) always find a slot."""
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        job = re.search(r"(?ms)^  mutation:\n(.*?)(?=^  \S|\Z)", ci).group(1)
        found = re.search(r"(?m)^      max-parallel: ([0-9]+)$", job)
        self.assertIsNotNone(found, "the mutation job has no max-parallel")
        self.assertLessEqual(int(found.group(1)), 16)

    def test_each_mutant_a_test_names_is_one(self):
        """E486 (the eighth skeptic: three tests named mutants that no longer were, sixteen more were found): the
        trailing comment on a test names the mutants it kills (`local/mutate.py`); a name there that is no mutant's
        claims a measurement nothing makes."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("mutate", BOOT / "local" / "mutate.py")
        mutate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mutate)
        names = {m[0] for m in mutate.MUTANTS}
        dead = []
        for path in sorted((BOOT / "tests").glob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                found = re.search(r"def test_\w+\(self[^)]*\):[ \t]+#(.*)", line)
                for word in found.group(1).split() if found else ():
                    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+", word) and word not in names:
                        dead.append(f"{path.name}:{number} {word}")
        self.assertEqual(dead, [], "a test names a mutant local/mutate.py does not have")

    def test_a_stale_anchor_is_seen_before_any_mutant_runs(self):  # mutate_stale_anchor_unseen
        """E504: on 2026-11-02 (run 41376835109) E502 rewrote the shard list a mutant's anchor quoted; the anchor was
        found 0 times, and only its one shard of 64 said so, after the whole run. Each shard now checks every anchor
        first: one missing or found twice is named, a file that is gone too."""
        import importlib.util
        import tempfile
        spec = importlib.util.spec_from_file_location("mutate", BOOT / "local" / "mutate.py")
        mutate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mutate)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.py").write_text("x = 1\ny = 2\ny = 2\n", encoding="utf-8")
            mutants = [("fresh", "a.py", "x = 1\n", "x = 0\n", ""), ("gone", "a.py", "z = 3\n", "z = 0\n", ""),
                       ("twice", "a.py", "y = 2\n", "y = 0\n", ""), ("no_file", "b.py", "x", "y", "")]
            self.assertEqual(mutate.stale_anchors(Path(tmp), mutants),
                             ["gone (a.py: found 0x)", "twice (a.py: found 2x)", "no_file (b.py: found 0x)"])


class MutantTimeoutTest(unittest.TestCase):
    """E738: on 2026-11-23 main's no-hint daily run 45180563969 went red because one mutant's run passed its 900 s limit:
    `subprocess.TimeoutExpired` was not caught, shard 7 crashed, wrote no records, and its log never named the mutant. A
    run past the limit is now a recorded outcome: never a kill (`04:28` counts a kill only from a red the tests give,
    and a run that never ends gives none), named with its file in the log and the record, and the shard runs the rest
    and fails."""

    @staticmethod
    def mutate():
        return MutationShardTest.mutate()

    def test_a_run_past_the_limit_raises_and_is_never_a_kill(self):
        # mutate_timeout_crashes_the_shard mutate_timeout_counted_killed mutate_hanging_test_verifies_a_kill
        import subprocess
        mutate = self.mutate()
        seen = {}

        def hang(argv, **kw):
            seen["timeout"] = kw.get("timeout")
            raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
        with mock.patch.object(mutate.shutil, "copytree"), mock.patch.object(mutate.shutil, "copy2"), \
                mock.patch.object(mutate.subprocess, "run", hang):
            with self.assertRaises(mutate.MutantTimeout) as caught:
                mutate.run_mutant(3, None)
        self.assertEqual(seen["timeout"], mutate.MUTANT_TIMEOUT_S)
        self.assertIn(f"{mutate.MUTANT_TIMEOUT_S} s", str(caught.exception))
        mutant = ("m_x", "f", "o", "n", "w")

        def world(hint_hangs: bool, suite_hangs: bool, suite_kills: bool = True):
            def run(index, m, tests=()):
                if (tests and hint_hangs) or (not tests and suite_hangs):
                    raise mutate.MutantTimeout("timed out: no test run finished in 900 s")
                return (True, "test_m.T.test_t", 1.0) if tests else (suite_kills, "test_z.Z.test_z", 9.0)
            return run
        for hint, hint_hangs, suite_hangs, want in (
                (None, False, True, (False, "timed out: no test run finished in 900 s", float(mutate.MUTANT_TIMEOUT_S),
                                     "timeout")),
                ("test_m.T.test_t", True, True, (False, "timed out: no test run finished in 900 s",
                                                 2.0 * mutate.MUTANT_TIMEOUT_S, "timeout")),
                ("test_m.T.test_t", True, False, (True, "test_z.Z.test_z", mutate.MUTANT_TIMEOUT_S + 9.0, "suite"))):
            baseline = mutate.IsolatedBaseline()
            baseline.known["test_m.T.test_t"] = True
            with mock.patch.object(mutate, "run_mutant", world(hint_hangs, suite_hangs)):
                self.assertEqual(mutate.judge(3, mutant, hint, baseline), want, (hint, hint_hangs, suite_hangs))

        def alone(index, m, tests=()):
            raise mutate.MutantTimeout("timed out")
        with mock.patch.object(mutate, "run_mutant", alone):
            self.assertFalse(mutate.IsolatedBaseline().passes("test_m.T.test_t"))  # a hanging test verifies no kill

    def test_the_shard_runs_the_rest_names_the_mutant_and_fails(self):
        # mutate_timeout_shard_green mutate_timeout_file_unnamed mutate_baseline_timeout_crashes
        mutate = self.mutate()
        mutants = [("a_x", "seed/a.py", "o", "n", "w"), ("b_x", "seed/b.py", "o", "n", "w"),
                   ("c_x", "seed/c.py", "o", "n", "w")]

        def judge(index, mutant, hint, baseline):
            if mutant[0] == "b_x":
                return False, "timed out: no test run finished in 900 s", 900.0, "timeout"
            return True, "test_m.T.test_t", 1.0, "suite"
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "shard.jsonl"
            with mock.patch.object(mutate, "MUTANTS", mutants), mock.patch.object(mutate, "stale_anchors", lambda: []), \
                    mock.patch.object(mutate, "run_mutant", lambda *a, **k: (False, "", 0.0)), \
                    mock.patch.object(mutate, "judge", judge), \
                    mock.patch("sys.argv", ["mutate.py", "--record", str(record)]), \
                    mock.patch("sys.stdout", io.StringIO()) as out:
                self.assertEqual(mutate.main(), 1)
            rows = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["name"] for r in rows], ["a_x", "b_x", "c_x"])  # the rest of the shard is recorded
        self.assertEqual({k: rows[1][k] for k in ("name", "file", "killed", "via")},
                         {"name": "b_x", "file": "seed/b.py", "killed": False, "via": "timeout"})
        log = out.getvalue()
        self.assertRegex(log, r"(?m)^TIMEOUT  b_x .*seed/b\.py$")
        self.assertIn("timed out after 900 s, not killed: b_x (seed/b.py)", log)
        self.assertNotIn("SURVIVED", log)
        self.assertEqual(mutate.check_records(rows, mutants), ["b_x timed out in seed/b.py: no test run finished, "
                                                                "not killed"])

        def hangs(*a, **k):
            raise mutate.MutantTimeout("timed out: no test run finished in 900 s")
        with mock.patch.object(mutate, "MUTANTS", mutants), mock.patch.object(mutate, "stale_anchors", lambda: []), \
                mock.patch.object(mutate, "run_mutant", hangs), mock.patch("sys.argv", ["mutate.py"]), \
                mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(mutate.main(), 2)  # the unmutated tree itself hangs: said, not a crash
        self.assertIn("the unmutated code's tests timed out", err.getvalue())


class SystemMapTest(unittest.TestCase):
    """The owner's rule E301: `docs/harita.md`, the map of what connects to what, is drawn from the code by
    `local/system_map.py` and never by hand. A module, job, dependency or link changed without regenerating the
    map turns this red."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("system_map", BOOT / "local" / "system_map.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_the_committed_map_is_what_the_code_draws(self):
        drawn = self.mod.render().encode("utf-8")
        committed = (ROOT / "docs" / "harita.md").read_bytes()
        if committed != drawn:
            old, new = committed.decode("utf-8", "replace").split("\n"), drawn.decode("utf-8").split("\n")
            line = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
            self.fail(f"docs/harita.md is stale from line {line + 1}: run `python3 local/system_map.py` "
                      "from seed/bootstrap and commit the page")

    def test_it_sees_every_module_and_every_job(self):
        src = self.mod.Sources()
        self.assertEqual(set(self.mod.module_graph(src)), {p.stem for p in (BOOT / "snowball_bootstrap").glob("*.py")})
        jobs = self.mod.workflow_jobs(WORKFLOW)
        listed = re.findall(r"^  ([A-Za-z_][A-Za-z0-9_-]*):[ \t]*$", WORKFLOW.split("\njobs:\n", 1)[1], re.M)
        self.assertEqual(list(jobs), listed)
        self.assertEqual(jobs["yaz"].needs, ["cek", "getir", "kos", "cagir", "yeniden", "kanarya"])
        self.assertEqual(jobs["kanarya"].needs, ["cek"])  # seed-058 (E600): an exit request's canary, beside the rest
        self.assertEqual(jobs["getir"].needs, ["cek"])
        ran = {c for job in jobs.values() for c in job.commands}
        self.assertLessEqual({argv[0] for argv in bootstrap_invocations()}, ran)
        self.assertIn("fetch-deps", ran)  # run by the venv's python, not `python3`
        import argparse
        sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
        self.assertEqual(set(self.mod.cli_commands(self.mod.module_graph(src)["cli"])), set(sub.choices))
        page = self.mod.render(src)
        for name in list(jobs) + [p.stem for p in (BOOT / "snowball_bootstrap").glob("*.py")]:
            self.assertIn(f"`{name}`", page)

    def test_a_new_job_or_dependency_shows_up_by_regeneration(self):
        extra = "  audit:\n    needs: [yaz]\n    steps:\n      - run: python3 -m snowball_bootstrap control --root snap\n"
        rel = self.mod.WORKFLOW
        page = self.mod.render(self.mod.Sources(overrides={rel: WORKFLOW.rstrip("\n") + "\n\n" + extra}))
        self.assertIn('job_audit["job audit<br/>control"]', page)
        self.assertIn("job_yaz --> job_audit", page)
        self.assertIn("| `audit` | `yaz` | `control` |", page)

    def test_a_link_whose_evidence_is_gone_stops_the_drawing(self):
        launcher = (ROOT / self.mod.LAUNCHER).read_text(encoding="utf-8").replace('"gh", "workflow", "run"', '"gh"')
        with self.assertRaisesRegex(ValueError, "dispatch: gh workflow run"):
            self.mod.render(self.mod.Sources(overrides={self.mod.LAUNCHER: launcher}))
        with self.assertRaisesRegex(ValueError, "not a subcommand"):
            self.mod.render(self.mod.Sources(overrides={self.mod.WORKFLOW: WORKFLOW.replace(" pack --dir", " packs --dir")}))


class NothingStaleTest(unittest.TestCase):
    STALE = ("call.txt", "secrets.ANTHROPIC", "import anthropic", "anthropic==", "/tmp/call", "Anthropic SDK",
             "model SDK", "price_micros_per_mtok", "READER_APP", "BRAIN_TOKEN", "create-github-app-token")

    def test_the_old_api_design_has_left_no_trace(self):
        here = Path(__file__).resolve()
        files = [p for base in (BOOT, ROOT / "spec" / "tohum", ROOT / "README.md") for p in
                 ([base] if base.is_file() else base.rglob("*"))
                 if p.is_file() and p != here and "node_modules" not in p.parts and "__pycache__" not in p.parts
                 and p.suffix in (".py", ".md", ".yml", ".json", ".txt")]
        self.assertGreater(len(files), 50)
        for path in files:
            if path.name == "package-lock.json" or path.name.startswith("CHANGELOG"):
                continue  # the changelog (every page of it, `tohum/15` 1) is history
            text = path.read_text(encoding="utf-8", errors="replace")
            for term in self.STALE:
                if path.name == "config.py" and term == "price_micros_per_mtok":
                    continue  # named on purpose, to tell an operator the key was removed
                if path.name == "test_units.py" and term == "price_micros_per_mtok":
                    continue
                self.assertNotIn(term, text, f"{path.relative_to(ROOT)} still says {term!r}")


class CostPrincipleTest(unittest.TestCase):
    """E574 (the owner's decision, 2026-11-12): cost is an observation, not a gate. `tohum/00` Y12 states it, once, in
    the owner's words; no other page or prompt restates it, and it carries a duty and an order, never a number or a
    how."""

    Y12 = ("**Y12 Maliyet.** Maliyet bir gözlemdir, kapı değil. Kurucu, hafızasının ve çalışmasının maliyetini "
           "ölçer, eğilimini kaydeder ve büyümesini bir sorun olarak ele alır. Doğruluk, güvenlik ve zor işin "
           "tamamlanması her zaman önce gelir: maliyet gerekçesiyle hiçbir iş bırakılmaz, kısaltılmaz, kalitesi "
           "düşürülmez. Maliyeti düşürmek başlı başına bir hedef değildir; aynı sonuç daha az maliyetle elde "
           "edilebiliyorsa o yol tercih edilir. Maliyeti değiştiren bir değişiklik de her değişiklik gibi sınanır, "
           "kanıtlanır ve hakemce sonucuna göre yargılanır. Maliyet için sayısal eşik yoktur; hakem işi maliyete "
           "göre yargılamaz. Y3'ün bütçe durması bir kaçak frenidir: işi yargılamaz, yalnız durdurur.")

    def core(self):
        return spec_page("tohum", "00")

    def test_y12_is_the_owners_text_exactly(self):
        # cost_law_gets_a_line cost_law_loses_its_order cost_law_drops_referee cost_law_brake_is_a_verdict
        # cost_law_tells_how
        self.assertEqual(paragraph(self.core(), "**Y12 Maliyet.**"), self.Y12)

    def test_y12_is_a_duty_and_an_order_never_a_number(self):  # cost_law_gets_a_line
        body = re.sub(r"\bY[0-9]+", "", paragraph(self.core(), "**Y12 Maliyet.**"))
        self.assertIsNone(re.search(r"[0-9%$`]", body), body)  # no number, no unit, no pointer to a page

    def test_there_are_twelve_laws_and_the_anchor_says_so(self):  # cost_law_numbered_apart
        page = self.core()
        self.assertEqual(re.findall(r"(?m)^\*\*Y(\d+) ", page), [str(n) for n in range(1, 13)])
        self.assertIn("Çapa: yasalar Y1–Y12;", page)
        self.assertLessEqual(max(len(line) for line in page.splitlines()), 120)

    def test_the_budget_stop_it_names_is_in_y3_and_is_no_judgement_on_29e(self):
        # y3_budget_law_gone brake_page_says_judged
        """Y12 says a budget stop judges nothing; `29e` says the head is not judged (the result still reads `rejected`,
        E550) and Y3 is where the budgets stand. Under both the sentence is true; drop either and it is not."""
        self.assertIn("Bütçeler serttir; aşım temiz bir duruştur.", paragraph(self.core(), "**Y3 "))
        self.assertIn("baş yargılanmamıştır", flat(spec_page("tohum", "29e")))

    def test_the_core_never_sends_the_founder_to_the_cost_pages(self):  # core_points_at_the_ladder
        """The law gives a duty and an order. The core, which the Founder reads every session, names no cost page:
        where it looks is its own choice."""
        page = self.core()
        for pointer in ("`06`", "`20`", "`18a`", "`24a`"):
            self.assertNotIn(pointer, page)

    def test_the_principle_is_said_once_the_other_pages_point_to_it(self):
        # cost_principle_restated cost_pointer_gone cost_pointer_24_gone prompt_restates_the_cost_principle
        pages = sorted((ROOT / "spec" / "tohum").glob("*.md")) + [ROOT / "seed" / "founder" / "prompt.md"]
        said = [p.name for p in pages if not p.name.startswith("CHANGELOG")
                and "Maliyet bir gözlemdir" in flat(p.read_text(encoding="utf-8"))]
        self.assertEqual(said, ["00-cekirdek.md"])
        for prefix, where in (("06", "**ölçüsüdür** (Y12):"), ("24", "kapı değildir (Y12);"),
                              ("24a", "(Y12, `asama-0/12`)")):
            with self.subTest(page=prefix):
                self.assertIn(where, flat(spec_page("tohum", prefix)))

    def test_24a_does_not_say_the_founder_cannot_measure_its_cost(self):  # founder_cannot_measure_its_cost
        """Y12 has the Founder measure its own memory and work; `24a` says only who writes the session's `cost`
        row."""
        page = flat(spec_page("tohum", "24a"))
        self.assertNotIn("Kurucu kendi maliyetini ölçemez", page)
        self.assertIn("`kind: cost` satırını başlatıcı yazar", page)

    def test_the_founder_is_sent_to_the_core_at_every_session_start(self):  # prompt_drops_the_core
        """Y12 reaches the Founder only because the capsule's prompt names the core in its first step and the launcher
        opens with it (`24a` 3). Without either the law would stand in the repository unread."""
        prompt = flat((ROOT / "seed" / "founder" / "prompt.md").read_text(encoding="utf-8"))
        self.assertIn("`spec/tohum/00-cekirdek.md`", prompt.split("2. Hafızan:")[0])
        self.assertIn("açılış \"`00` ve `00a`'yı oku\"", flat(spec_page("tohum", "24a")))


if __name__ == "__main__":
    unittest.main()
