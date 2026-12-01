"""Seed epoch AR (2026-11-29): the report desk's answers to seed-109 (E757) and seed-110 (E758), under the owner's rule
that nothing loosens. seed-110: one rule, the cause is the first rule that was read and holds, and an unread fact leaves
its rule and every later rule unstated; (1) a verified red is reverted in the same cycle, `build_break` or `unknown` as
stated; (2) a red that names no test is a red and is reverted; (3) a green or flaky verdict beside an unread fact is no
decision, like `rerun` (no row, no revert, read again next cycle), which closes the accepted build's sentinel row that
read an unread fact as a pass (a tightening); `07:36-37`'s "other than `unknown`" is the trigger of a verdict that is
not `red`. seed-109: every candidate that can land on `brain/c/<id>` has `26p:38`'s dotless id, and a dotted ready
candidate is refused at `koş` with `candidate_id_invalid` (a tightening). The answers are appended to `29j` (63-80)
and `29u` (62-72); no cited line moves. Every fact is cited `page:line` and each citation is read here; the brain's
facts are cited at the brain commit the page names (the brain is not read here). Options a panel proposed and the
operator did not take are marked in CHANGELOG-26 and point at the register. The trailing comment on a test names the
mutants it kills (`local/mutate.py`)."""

import no_real_delays  # noqa: F401  (first: no test waits on a real delay, E751)
import json
import unittest
from pathlib import Path

BOOT = Path(__file__).resolve().parents[1]
ROOT = BOOT.parents[1]
TOHUM = ROOT / "spec" / "tohum"
R109 = "seed-109-the-closed-read-s-id-is-a-candidate-id-and-two-forms-of-candidate-id-stand"
R110 = "seed-110-a-red-verdict-beside-an-unread-fact-or-with-no-red-test-has-no-cause-the-pages-agree-on"
NOT_TAKEN = "seçilmedi: operatör kararı (kayıt)"


def page(prefix: str) -> str:
    found = sorted(TOHUM.glob(f"{prefix}-*.md"))
    assert len(found) == 1, (prefix, found)
    return found[0].read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def cited(prefix: str, first: int, last: int | None = None) -> str:
    return flat("\n".join(page(prefix).splitlines()[first - 1:last or first]))


def register_row(eid: str) -> str:
    rows = (ROOT / "docs" / "eksik-kaydi.md").read_text(encoding="utf-8").splitlines()
    return next(line for line in rows if line.startswith(f"| {eid} |"))


def changelog() -> list[str]:
    return (TOHUM / "CHANGELOG-26.md").read_text(encoding="utf-8").splitlines()


def label(row: str) -> str:
    """An item row's label: up to its first ` (` or `:`, a leading `(x)` and a `(<one character>)` kept in it."""
    i = row.index(")") + 1 if row.startswith("(") else 0
    while True:
        cut = min(k for k in (row.find(" (", i), row.find(":", i), len(row)) if k != -1)
        if row.startswith(" (", cut) and row[cut + 3:cut + 4] == ")":
            i = cut + 4
            continue
        return row[:cut]


def items(report: str) -> dict[str, str]:
    """The report's item rows in CHANGELOG-26, keyed by their label, each row flattened."""
    log = changelog()
    starts = [k for k, line in enumerate(log) if line.strip().startswith(f"`{report}` →")]
    assert len(starts) == 1, report
    rows: list[str] = []
    for line in log[starts[0] + 1:]:
        if line.startswith("  - "):
            rows.append(line[4:])
        elif line.startswith("    ") and rows:
            rows[-1] += " " + line.strip()
        else:
            break
    keyed: dict[str, str] = {}
    for row in rows:
        assert label(row) not in keyed, label(row)
        keyed[label(row)] = row
    return keyed


class UnreadFactTest(unittest.TestCase):
    """`29j:63-80` (seed-110): a verdict beside an unread fact, and a red that names no test."""

    def test_one_rule_an_unread_fact_is_no_pass(self):
        # ar_110_unread_passes ar_110_later_rule_stated ar_110_null_taken ar_110_producer_named ar_110_rerun_decides
        # ar_110_d7_unread
        text = cited("29j", 64, 71)
        for words in ("**Okunmamış olgu** (rapor masası uzlaşısı (2026-11-29), seed-110; `07:33-39`, `26f:12-22` ile "
                      "okunur; sıkılaştırma, sahibe bildirilir, hiçbir şey gevşemez).",
                      "`build_ok` ve lint toplamları Kurucu'nun kodunundur (`:59-60`), okunmamış olabilir;",
                      "`cause` komutu `null` almaz (`:53`), vakalar değişmez.",
                      "Tek kural: neden, okunmuş ve tutan ilk kuraldır; okunmamış olgu kendi kuralını ve sonraki her "
                      "kuralı söylenmemiş bırakır, geçti sayılmaz.",
                      "Nöbetçinin `rerun` olmayan her kararında neden:"):
            self.assertIn(words, text, words)
        self.assertIn("Kurucu'nun hakem kodunda üretilir; tohum `build_ok`'un ve nöbetçinin lint toplamının "
                      "üreticisini adlandırmaz.", cited("29j", 59, 60))
        self.assertIn('"build_ok": bool', cited("29j", 53))
        self.assertTrue(cited("29j", 53).startswith("`python -m gate.revert cause`;"))
        self.assertIn("Tutan ilk kural: `build_break` (`build_ok` yanlış);", cited("29j", 56))
        self.assertIn("değilse `unknown`.", cited("29j", 58))
        # review S2: D7's "green or a revert" is read with (3)
        self.assertIn("`sentinel` satırı (`26f:12-15`, `asama-0/01:43`) yalnız olgular okunmuşken yazılır.",
                      cited("29j", 76, 78))
        self.assertIn("| D7 nöbet |", (ROOT / "spec" / "asama-0" / "01-amac.md").read_text(encoding="utf-8")
                      .splitlines()[42])
        self.assertIn("| yeşil ya da geri alma |", (ROOT / "spec" / "asama-0" / "01-amac.md").read_text(encoding="utf-8")
                      .splitlines()[42])

    def test_what_counts_as_read_lint_totals(self):
        # ar_110_lint_partial_read ar_110_lint_side_read ar_110_lint_empty_read ar_110_lint_some_tools
        # (review M2): a missing tool, a missing side or an empty map is unread
        text = cited("29j", 64, 71)
        self.assertIn("Lint toplamları yalnız tabanın her aracının `before`'u da `after`'ı da okunmuşsa okunmuştur; "
                      "eksik araç, eksik taraf ya da boş eşlem okunmamıştır.", text)
        self.assertIn("her aracın merge'ün ilk ebeveynindeki ve baştaki toplamı", cited("29j", 55, 56))
        self.assertIn("Beyin bir repoya bağlandığında her aracın mevcut ihlallerinden bir taban", cited("07", 22))

    def test_build_break_and_lint_regression_revert_every_verdict(self):
        # ar_110_unread_build_break ar_110_build_false_green_held ar_110_rose_needs_all ar_110_rose_no_revert
        # ar_110_lint_unread_misread (review M1, M2): the table holds for green and flaky too
        text = cited("29j", 68, 71)
        for words in ("Nöbetçinin `rerun` olmayan her kararında neden: `build_ok` yanlış okunduysa `build_break`; doğru "
                      "okunup okunmuş bir aracın toplamı arttıysa, öteki araçlar ne olursa olsun, `lint_regression`; ikisi "
                      "de merge'ü aynı devirde geri alır (`07:37-38`).",
                      "Böyle bir neden yokken `build_ok` ya da toplamlar okunmamışsa neden `unknown`'dır:"):
            self.assertIn(words, text, words)

    def test_a_verified_red_is_reverted_at_once_with_the_stated_cause(self):
        # ar_110_red_waits ar_110_test_regression_kept ar_110_52574e0_dropped ar_110_73e96d2_accepted
        text = cited("29j", 72, 73)
        for words in ("- (1) Doğrulanmış `red` (3/3) olgu beklenmeden aynı devirde geri alınır.",
                      "Beklemek (hiç bitmez) ve okunmamış olgunun yanında `test_regression` reddedildi;",
                      "beyin `52574e0`'da kurulduğu gibi, `73e96d2`'nin reddi durur."):
            self.assertIn(words, text, words)
        self.assertIn("sonra hakemin `gate.revert` işi o merge'ü geri alır.", cited("07", 33, 35))
        self.assertIn("`red` kararın sonu geri alma satırıdır", cited("26f", 14, 15))

    def test_a_red_that_names_no_test_is_a_red(self):  # ar_110_no_test_not_red ar_110_no_test_unfinished ar_110_40_miscited
        text = cited("29j", 74, 75)
        for words in ("- (2) Test adlandırmayan `red` (`:40-41`, hiçbir koşunun sonucu yok) da `red`'dir ve geri alınır, "
                      "`unknown` dahil (kurulduğu gibi); sonu geri alma satırıdır (`26f:14-15`).",
                      "\"Kırmızı değil\" reddedildi: sıfır sonucu geçti okur."):
            self.assertIn(words, text, words)
        self.assertIn("(ya da hiçbir koşunun sonucu yoksa) karar `red`", cited("29j", 40, 41))
        self.assertIn("**Sıfır test, kırmızıdır.**", cited("04", 42))

    def test_a_green_or_flaky_verdict_beside_an_unread_fact_is_no_decision(self):
        # ar_110_green_ends ar_110_green_reverted ar_110_cycle_bound ar_110_merge_finished ar_110_sentinel_unread
        # ar_110_field_reserved
        text = cited("29j", 76, 78)
        for words in ("- (3) `green` ya da `flaky` karar bitmez, `rerun` gibi: satır yok, geri alma yok;",
                      "merge bitmemiş kalır (`26f:20-22`), baş sonraki devirde okunur, hiçbir devir sayısı onu bitirmez.",
                      "`sentinel` satırı (`26f:12-15`, `asama-0/01:43`) yalnız olgular okunmuşken yazılır.",
                      "Olgu `yaz` satırında `null`'dır (beynin adıyla `facts`, `52574e0`)."):  # review S3
            self.assertIn(words, text, words)
        for loose in ("aynı devirde yukarıdaki nedenle geri alınır", "satırıyla biter", "devir sonra", "devir bekler"):
            self.assertNotIn(loose, cited("29j", 63, 80), loose)
        self.assertIn("`rerun` karar değildir, satır yazılmaz;", cited("26f", 14))
        self.assertIn("ya da `flaky` kararı bu satırla yazılır;", cited("26f", 14))
        self.assertIn("Nöbetçisi bitmemiş merge varken kapı merge etmez", cited("26f", 21, 22))
        self.assertIn("alan adını yalnız `26`–`26f`, `30d` ve `30e` tanımlar", flat(page("26f").splitlines()[8]
                                                                                   + " " + page("26f").splitlines()[9]))

    def test_07s_other_than_unknown_is_the_trigger_of_a_verdict_that_is_not_red(self):
        # ar_110_07_scope_red ar_110_red_needs_cause ar_110_seed065_unsaid
        text = cited("29j", 79, 80)
        for words in ("- `07:36-37`'nin \"`unknown` dışında\" koşulu yalnız `red` olmayan (`green`, `flaky`) kararlar "
                      "içindir (seed-065);",
                      "`red` kararı her nedenle, `unknown` dahil geri alınır; `26f:14` ile çelişki kalkar."):
            self.assertIn(words, text, words)
        self.assertIn("kararıdır (seed-065, E631): `29j`'nin `cause` kuralı", cited("07", 36))
        self.assertIn("`unknown` dışında bir neden verirse merge geri alınır; kırmızı test olmadan da `build_break` ve "
                      "`lint_regression` geri alınır", cited("07", 37, 38))

    def test_appended_only_and_the_page_fits(self):  # ar_110_answer_moved ar_29j_line_moved
        lines = page("29j").splitlines()
        self.assertTrue(lines[61].startswith("araç toplamı arttı;"))  # 29j:62, as it was
        self.assertTrue(lines[58].startswith("Geri almanın kendisi `refs`'in `revert` işlemidir;"))  # 29j:59, as it was
        self.assertTrue(lines[50].startswith("## `cause` (MF13"))  # 29j:51, as it was
        self.assertEqual(lines[62], "")
        self.assertTrue(lines[63].startswith("**Okunmamış olgu**"))
        self.assertEqual(len(lines), 80)
        self.assertEqual([n for n, line in enumerate(lines[62:], 63) if len(line) > 120], [])


class CandidateIdTest(unittest.TestCase):
    """`29u:62-72` (seed-109): one id form for every candidate that can land on `brain/c/<id>`."""

    def test_one_dotless_form_held_by_the_guard_and_at_kos(self):
        # ar_109_dot_allowed ar_109_guard_wide ar_109_ready_exempt ar_109_ready_passes ar_109_cycle_refused
        # ar_109_runtime_unrefused ar_109_26p_miscited
        text = cited("29u", 63, 72)
        for words in ("**Aday kimliğinin tek biçimi** (rapor masası uzlaşısı (2026-11-29), seed-109; sıkılaştırma, sahibe "
                      "bildirilir).",
                      "`brain/c/<id>` dalına inebilen her adayın kimliği `26p:38`'in biçimindedir: "
                      "`[A-Za-z0-9][A-Za-z0-9_-]{0,127}`, noktasız (kimlik dalın adıdır, `26p:76`; yukarıda `:61`).",
                      "`:50`'nin `<id>`'si budur; koruma kapalı okumayı yalnız `<id>`'si bu biçimde olan baş için kabul eder.",
                      "Hazır aday (`candidates/<hedef>/<cid>/`, `26c:55`) da bu biçimdedir: noktalı ya da başka biçimli bir "
                      "`<cid>` `koş`'ta `candidate_id_invalid` ile reddedilir, onun için bir şey yazılmaz (`26p:40` gibi); "
                      "ret yalnız o adayındır.",
                      "Çalışma-zamanı adayının noktalı kimliğini `koş` reddeder (`26p:40`), koruma da reddeder.",
                      "Geniş biçim (nokta olabilir; yalnız git'in dal adı saymadığı `..`, sondaki `.` ve `.lock` "
                      "reddedilir) alınmadı: bunların hepsinde nokta vardır."):
            self.assertIn(words, text, words)
        self.assertNotIn("`[A-Za-z0-9][A-Za-z0-9._-]{0,127}`", text)
        self.assertIn("Aday kimliği `[A-Za-z0-9][A-Za-z0-9_-]{0,127}`'dir, noktasız", cited("26p", 38))
        self.assertIn("Başka bir `<id>` `candidate_id_invalid` ile reddedilir, altına bir şey yazılmaz.", cited("26p", 40))
        self.assertIn("(kimlik aynı zamanda dalın adıdır, `26p:38-39`)", cited("26p", 76))
        self.assertIn("`<id>` aday kimliğidir.", cited("29u", 50))
        self.assertTrue(cited("29u", 61).endswith("yolundaki addır, `26p:37-39`)."))
        self.assertTrue(cited("26c", 55).startswith("**Hazır aday** (`candidates/<hedef>/<cid>/`, beyin):"))

    def test_the_organ_id_keeps_its_form(self):  # ar_109_organ_narrowed ar_109_26r_unread
        text = cited("29u", 63, 72)
        self.assertIn("`26r:17`'nin \"yalnız çalışma-zamanı aday kimlikleri\" sözü organ kimliğine karşıdır; organ "
                      "kimliğinin biçimi (`26r:15-16`, nokta olabilir) değişmez.", text)
        self.assertIn("`[A-Za-z0-9][A-Za-z0-9._-]{0,127}` (nokta olabilir).", cited("26r", 15, 16))
        self.assertIn("`26p:38`'in noktasız kuralı yalnız çalışma-zamanı aday kimlikleri içindir", cited("26r", 17))

    def test_the_live_fact(self):  # ar_109_count_wrong ar_109_dotted_found
        self.assertIn("Olgu (2026-11-29, beyin `64b9829`): beynin yedi hazır adayının (`toy` beş, `copy` iki) hiçbirinin "
                      "kimliğinde nokta yoktur.", cited("29u", 63, 72))

    def test_appended_only_and_the_page_fits(self):  # ar_109_answer_moved ar_29u_line_moved
        lines = page("29u").splitlines()
        self.assertTrue(lines[60].startswith("bir kimlik verir (kimlik, üreticinin"))  # 29u:61, as it was
        self.assertTrue(lines[46].startswith("**Kapalı PR'ların okuması**"))  # 29u:47, as it was
        self.assertEqual(lines[61], "")
        self.assertTrue(lines[62].startswith("**Aday kimliğinin tek biçimi**"))
        self.assertEqual(len(lines), 72)
        self.assertEqual([n for n, line in enumerate(lines[61:], 62) if len(line) > 120], [])


class RecordsTest(unittest.TestCase):
    def test_the_register_rows(self):
        # ar_e757_open ar_e757_not_tightened ar_e757_sonnet_adopted ar_e758_open ar_e758_not_tightened
        # ar_e758_opus_adopted ar_e758_bound_set ar_e758_m1_unsaid ar_e758_m2_unsaid
        row = register_row("E757")
        for words in ("seed-109 (Kurucu raporu)", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "operatör kararı, sahibin yetkisiyle, sahibin gevşetmeme kuralı altında: Opus'un daha sıkı tek "
                      "biçimi", "`29u:63-72`", "**Sıkılaştırma** (sahibe bildirilir): korumanın biçimi ve hazır adayın "
                      "kimliği daralır.", "Sonnet'in seçimi (geniş biçim kurulduğu gibi, artı T2:",
                      ") benimsenmedi:", f"\"{NOT_TAKEN}\" buraya işaret eder", "Gevşetme yok"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| seed-109; E754 | kapandı (tohum dönemi AR; aday kimliği tek biçimdir, sahibe "
                                     "bildirilir) |"))
        row = register_row("E758")
        for words in ("seed-110 (Kurucu raporu)", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "`29j:64-80`", "neden okunmuş ve tutan ilk kuraldır",
                      "(3) `build_ok` yanlışsa `build_break`, doğru okunup okunmuş bir aracın toplamı arttıysa "
                      "`lint_regression` her kararda merge'ü aynı devirde geri alır (`07:37-38`); bunlar tutmazken "
                      "`build_ok`'u okunmamış ya da doğru okunup lint toplamları okunmamış `green` ya da `flaky` bitmez: "
                      "`rerun` gibi karar yok, satır yok, geri alma yok, baş sonraki devirde okunur (PR #46 incelemesi M1).",
                      "eksik araç, eksik taraf ya da boş eşlem okunmamıştır (PR #46 incelemesi M2).",
                      "**Sıkılaştırma** (sahibe bildirilir): kabul edilmiş yapımın okunmamış olguyu geçti sayan "
                      "`sentinel` satırı kapandı.",
                      "Opus'un (3) için \"aynı devirde o nedenle geri alınır\"ı benimsenmedi:",
                      f"\"{NOT_TAKEN}\" buraya işaret eder",
                      "tutulan nöbetçi canlı görüldükten sonraki ilk döneme ertelendi", "Gevşetme yok"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| seed-110; seed-065; E631; seed-044 | kapandı (tohum dönemi AR; okunmamış "
                                     "olgu geçti sayılmaz, sahibe bildirilir) |"))
        for eid in ("E757", "E758"):
            self.assertEqual(register_row(eid).count("|"), 7, eid)

    def test_this_entry_opens_with_its_first_task(self):
        # ar_first_task_not_first ar_changelog_unindexed ar_index_unlisted ar_owner_rule_unsaid ar_both_panels_unsaid
        # ar_109_answers_missing ar_110_answers_missing ar_tightenings_unsaid
        log = changelog()
        entry = flat("\n".join(log).split("\n- 2.2 (2026-11-29, E757–E758", 1)[1])
        self.assertIn("**İlk iş** (`25` 10b). Teslimden itibaren önyükleme hakeminin hiçbir denetimi kırmızı olmaz",
                      entry[:400])
        for words in ("Kurucu'nun bugünkü işi sürer, sırası `CHANGELOG-14`'ünkidir.",
                      "Sahibin kuralı: hiçbir şey gevşemez; iki panelin önerileri de sıkılaştırmadır.",
                      f"alınmayanın satırı \"{NOT_TAKEN}\" der.",
                      "`build_ok`'u okunmamış ya da doğru okunup lint toplamları okunmamış `green` ya da `flaky` karar "
                      "bitmez (`build_break` ve `lint_regression` yine aynı devirde geri alınır), kurulanın onu geçti "
                      "sayan `sentinel` satırı kapanır; eksik araç, taraf ya da boş eşlem okunmamıştır (`29j:64-80`, E758);",
                      "noktalı hazır aday `koş`'ta `candidate_id_invalid` (`29u:63-72`, E757).",
                      "Opus ve Sonnet paneli, iki panelin madde satırları birleşik", "Gevşetme yok; sahip kararı gerekmez;",
                      "seed-110 Kurucu'nun engellenmiş maddesini yanıtlar, seed-109 engellemez; `29j:1-62`, `29u:1-61` yer "
                      "değiştirmedi."):
            self.assertIn(words, entry, words)
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("| `tohum/CHANGELOG-26.md` | Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Beşinci Kayıtları |", index)
        self.assertEqual(log[0], "# Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Beşinci Kayıtları")
        top = (TOHUM / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(top[9].startswith("- 2.2 (2026-11-29, E757–E758; tohum dönemi AR,"))  # under epochs AU's, AT's and AS's entries
        self.assertTrue(top[9].endswith("`CHANGELOG-26.md`; başında **İlk iş**."))
        self.assertLessEqual(len(top), 70)  # AF's room
        self.assertLessEqual(len(log), 80)
        self.assertEqual([n for n, line in enumerate(log, 1) if len(line) > 120], [])
        answers = json.loads((BOOT / "reports" / "answers.json").read_text(encoding="utf-8"))["answers"]
        self.assertEqual([(a["id"], a["kind"]) for a in answers if a["changelog"] == "CHANGELOG-26"],
                         [(R109, "answered"), (R110, "answered")])

    def test_every_item_of_seed_109_and_the_option_not_taken(self):
        # ar_109_items_dropped ar_109_gap_unmarked ar_109_meanwhile_unmarked ar_109_a_unmarked ar_109_b_unmarked
        # ar_109_a_not_chosen ar_109_chosen_marked ar_109_attribution_swapped
        rows = items(R109)
        self.assertEqual(list(rows), ["evidence_test", "dayanak", "iki biçim", "boşluk", "arada", "çalışma-zamanı",
                                      "soru (a)", "soru (b)", "\"hiçbir şey kırmızı değil\""])
        for name in ("boşluk", "arada", "soru (a)", "soru (b)"):
            self.assertIn(NOT_TAKEN, rows[name], name)
        for name in ("evidence_test", "dayanak", "iki biçim", "çalışma-zamanı", "\"hiçbir şey kırmızı değil\""):
            self.assertNotIn(NOT_TAKEN, rows[name], name)
        self.assertIn("seçildi (`29u:63-72`; Opus);", rows["soru (a)"])
        self.assertIn("Sonnet'in reddi: " + NOT_TAKEN, rows["soru (a)"])
        self.assertIn("Sonnet'in seçimi ve T2: " + NOT_TAKEN, rows["soru (b)"])
        self.assertIn("kurulduğu gibi benimseme (Sonnet): " + NOT_TAKEN, rows["arada"])
        self.assertIn("hepsinde nokta vardır, tek biçim kapatır (`29u:69-70`)", rows["arada"])
        self.assertIn("Sonnet'in \"geniş biçim\"i: " + NOT_TAKEN, rows["boşluk"])
        self.assertIn("teyit edildi, engellemez (Opus ve Sonnet)", rows["\"hiçbir şey kırmızı değil\""])

    def test_every_item_of_seed_110_and_the_option_not_taken(self):
        # ar_110_items_dropped ar_110_review_unmarked ar_110_soru3_unmarked ar_110_devir_unmarked ar_110_soru3_not_sonnet
        # ar_110_wait_adopted ar_110_c_adopted ar_110_chosen_marked ar_110_not_red_unsaid ar_110_soru3_build_break_held
        # ar_110_evidence_confirmed
        rows = items(R110)
        self.assertEqual(list(rows), ["evidence_test", "giriş", "(1) durum", "(1) a", "(1) b", "(1) c", "(1) inceleme",
                                      "(1) kurulan", "(1) soru", "(2) durum", "(2) kurulan", "(2) soru", "testler",
                                      "güncelleme", "(3) durum", "(3) soru", "(3) devir", "(3) inceleme", "kapanış"])
        for name in ("(1) inceleme", "(3) soru", "(3) devir"):
            self.assertIn(NOT_TAKEN, rows[name], name)
        for name in set(rows) - {"(1) inceleme", "(3) soru", "(3) devir"}:
            self.assertNotIn(NOT_TAKEN, rows[name], name)
        self.assertIn("Opus'un \"(3) geri alınır\"ı: " + NOT_TAKEN, rows["(1) inceleme"])
        self.assertIn("Opus'un \"aynı devirde o nedenle geri alınır\"ı: " + NOT_TAKEN, rows["(3) soru"])
        self.assertIn("yanıtlandı: `build_break` ve `lint_regression` aynı devirde geri alınır (`07:37-38`; PR #46 "
                      "incelemesi M1); değilse bitmez: `rerun` gibi karar yok, satır ve geri alma yok, baş sonraki devirde "
                      "okunur (`29j:76-78`; Sonnet);", rows["(3) soru"])
        self.assertIn("Opus'un \"beklenen devir yok\"u: " + NOT_TAKEN, rows["(3) devir"])
        self.assertIn("reddedildi: hiç bitmez", rows["(1) b"])
        self.assertIn("reddedildi: okunmamış `build_ok`'u doğru okur;", rows["(1) c"])
        self.assertIn("\"kırmızı değil\" reddedildi: sıfır sonucu geçti okur;", rows["(2) soru"])
        self.assertIn("(`29j:69-73`; Opus ve Sonnet)", rows["(1) soru"])
        self.assertIn("okunmuş aracın artışı `lint_regression`, eksik araç, taraf ya da boş eşlem okunmamış (PR #46 "
                      "incelemesi M2);", rows["(1) soru"])
        # review S1: the report's 26f:11-14 is one line off, not confirmed
        self.assertIn("yalnız `26f:11-14` bir satır kaymıştır, paragraf `26f:12-15`'tir", rows["evidence_test"])
        self.assertNotIn("teyit edildi", rows["evidence_test"])
        self.assertEqual(page("26f").splitlines()[10], "")
        self.assertTrue(cited("26f", 12).startswith("**Nöbetçinin sonu**"))


if __name__ == "__main__":
    unittest.main()
