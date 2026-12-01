"""Seed epoch AS (2026-11-30): the report desk's answer to seed-111 (E759), under the owner's rule that nothing loosens.
Every exit 126 or 127 of a called organ's entry is a run that is not valid: the exit code does not tell docker's failed
start from an entry that started and itself ended 126 or 127. The reason is `entry_not_runnable`, the Founder's own name
in the withdrawn build (brain `caa0d06`, withdrawn by `2ce0115`), after `red_control_green`; the run's own `status` is
that reason (a tightening of the build, where it stayed `ok`); nothing is kept and the cycle goes on. `26p:21`'s "çıkış
kodu ne olursa olsun" does not reach 126 and 127, because it speaks of a valid run; the price is stated; `26r:10-11`'s
"no new tightening" and `:45`'s "as built" are corrected for `:49-50`. The answer is appended to `26r` (54-80); no cited
line moves and `26p` (80 lines) is not edited. Every page fact is cited `page:line` and each citation is read here; every
"adopted as built" clause cites the brain file:line at `caa0d06` (the brain is not read here). The option a panel
proposed and the operator did not take is marked in CHANGELOG-27 and points at the register. The trailing comment on a
test names the mutants it kills (`local/mutate.py`)."""

import no_real_delays  # noqa: F401  (first: no test waits on a real delay, E751)
import json
import unittest
from pathlib import Path

BOOT = Path(__file__).resolve().parents[1]
ROOT = BOOT.parents[1]
TOHUM = ROOT / "spec" / "tohum"
R111 = "seed-111-an-organ-whose-language-the-image-lacks-has-a-valid-run-as-built-and-26r-says-not-valid"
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
    return (TOHUM / "CHANGELOG-27.md").read_text(encoding="utf-8").splitlines()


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
    """The report's item rows in CHANGELOG-27, keyed by their label, each row flattened."""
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


class EntryNotRunnableTest(unittest.TestCase):
    """`26r:54-80` (seed-111): an organ's entry that ends 126 or 127."""

    def test_the_heading_names_the_build_and_the_tightening(self):  # as_111_header_no_commit as_111_tightening_unsaid
        text = cited("26r", 55, 56)
        for words in ("**İmaj, devam: çalıştırılamayan giriş noktası** (rapor masası uzlaşısı (2026-11-30), seed-111; "
                      "sıkılaştırma, sahibe bildirilir, hiçbir şey gevşemez).",
                      "Beyin satırları `caa0d06`'da `referee/` altındadır; `2ce0115` o yapımı geri çekti."):
            self.assertIn(words, text, words)

    def test_every_126_or_127_is_a_run_that_is_not_valid(self):
        # as_111_only_docker_start as_111_codes_told_apart as_111_red_control_miscited as_111_125_by_source
        # as_111_docker_only_not_loosening as_111_second_sign_taken
        text = cited("26r", 57, 63)
        for words in ("- (2) Çağrılmış bir organın giriş noktasının **her** 126 ya da 127 çıkışı geçerli olmayan koşudur.",
                      "Çıkış kodu docker'ın başlatamadığı girişi, başlayıp kendisi 126 ya da 127 ile biten girişten "
                      "ayırmaz; ikisi de bu koşudur.",
                      "126 ve 127 çalışma ortamının kodlarıdır (bulunamayan ya da çağrılamayan komut; docker, kabuk, "
                      "`env`): kırmızı kontrol onları zaten sonuç saymaz (`runner/contained.py:153`, `contained.py:826`), "
                      "125 kaynağı ne olursa olsun `runner_fault`'tur (`contained.py:798`).",
                      "Yalnız docker'ın başlatamadığını geçersiz saymak `:49-50`'yi gevşetir (dili eksik, başlamış bir "
                      "sarmalayıcı geçerli kalırdı) ve ikinci bir işaret ister (stderr'in metni; sarmalayıcı, yoklama ya "
                      "da bayrak, `:19-20`; \"hiçbir şey yazılmadı\"; imajın yoklanması): reddedildi."):
            self.assertIn(words, text, words)
        self.assertIn("dili o imajda olmayan organın koşusu geçerli değildir, nedeni koşununkidir.", cited("26r", 49, 50))
        self.assertIn("kapsayıcının yazıldığı gibi koştuğu komut, sonuna bir şey eklenmez.", cited("26r", 18, 19))

    def test_the_reason_and_the_runs_own_status(self):
        # as_111_name_changed as_111_name_uncited as_111_status_ok as_111_reason_first as_111_order_before_control
        # as_111_output_kept as_111_kept_uncited as_111_cycle_stops as_111_status_not_tightening as_111_status_everywhere
        # as_111_test_line_269
        text = cited("26r", 64, 70)
        for words in ("- (1) Neden `entry_not_runnable`'dır; ad (Kurucu'nun), iki kod ve kural kurulduğu gibi benimsendi "
                      "(`runner/organs.py:76-77`, `organs.py:144-145`).",
                      "`valid` yanlıştır, `reasons` onunla biter, kırmızı kontrol yeşil kaldıysa `red_control_green`'den "
                      "sonra.",
                      "Hiçbir şey tutulmaz, `output` `{sha256: null, reasons: [run_invalid]}`'dır (`26p:24`; kurulduğu "
                      "gibi, `runner/kos.py:333-335`); devir sürer (`26p:26-27`).",
                      "`ok` olacak koşunun `status`'u `entry_not_runnable`'dır;",
                      # review M1: the build's "status stays ok" is test_organs.py:270 at caa0d06, not :269
                      "Bu, yapımın sıkılaştırmasıdır (orada `ok` kalıyordu, `test_organs.py:270`; `:50`), yalnız "
                      "çağrılmış organın koşusundadır; ötekiler değişmez."):
            self.assertIn(words, text, words)
        self.assertNotIn("`test_organs.py:269`", flat(page("26r")))
        self.assertTrue(cited("26p", 24).startswith("- Geçerli olmayan koşu (kırmızı kontrol yeşil kaldı,"))
        self.assertIn("hiçbir şey tutmaz", cited("26p", 24))
        self.assertIn("Her durumda organın girdisi nedeni adlandırır, devir sürer (`26k` T2).", cited("26p", 26, 27))

    def test_a_status_that_is_already_not_ok_stays(self):
        # as_111_breach_replaced as_111_breach_reason_dropped as_111_reason_before_breach as_111_breach_hidden
        # as_111_breach_miscited as_111_unreadable_unsaid as_111_limit_unsaid
        # review S1 (a tightening): a 126/127 run with another status keeps it and its reason; entry_not_runnable follows
        text = cited("26r", 67, 70)
        for words in ("`ok` olmayan durum (`breach:in_changed`, `contained.py:800-801`; `unreadable_output`; "
                      "`limit_hit:*`) ve nedeni kalır, `entry_not_runnable` ondan sonradır: ihlal gizlenmez.",):
            self.assertIn(words, text, words)
        self.assertIn("Beyin satırları `caa0d06`'da `referee/` altındadır;", cited("26r", 55, 56))

    def test_every_as_built_clause_cites_the_build(self):  # as_111_name_uncited as_111_kept_uncited
        # desk rule 2026-11-30: an "adopted as built" clause cites the brain file:line at the named build commit
        text = cited("26r", 55, 80)
        for clause, line in (("kurulduğu gibi benimsendi (", "`runner/organs.py:76-77`, `organs.py:144-145`"),
                             ("kurulduğu gibi, ", "`runner/kos.py:333-335`")):
            self.assertIn(clause + line, text, clause)
        self.assertEqual(text.count("kurulduğu gibi"), 3)  # the two above and :45's, quoted in the correction

    def test_26p21_does_not_reach_126_or_127(self):  # as_111_26p21_whole as_111_26p21_valid_unsaid
        text = cited("26r", 71, 72)
        for words in ("- `26p:21`'in istisnası: \"çıkış kodu ne olursa olsun\" 126 ve 127'ye ulaşmaz.",
                      "`26p:21` ile tutarlıdır: o satır **geçerli** koşuyu söyler; 125, 126 ve 127 kapsayıcının "
                      "kodlarıdır, girişin sonucu değildir, bu koşu geçerli değildir."):
            self.assertIn(words, text, words)
        self.assertIn("çağrılmış bir organın geçerli koşusu, giriş noktasının çıkış kodu ne olursa olsun tutulur",
                      cited("26p", 21))

    def test_the_price_and_the_exec_bit(self):  # as_111_price_unsaid as_111_exec_bit_other
        text = cited("26r", 73, 74)
        for words in ("- Bedel: başlayıp kendisi 126 ya da 127 ile biten giriş çıktı tutmaz; tutulsun isteyen başka bir "
                      "kodla biter.",
                      "Çalıştırma biti tanımda yoktur (`:24-25`): `/in` altındaki dosyayı komut diye adlandıran girişin "
                      "126'sı da budur."):
            self.assertIn(words, text, words)
        self.assertIn("çalıştırma biti ve `files`'ın sırası hash'e girmez.", cited("26r", 24, 25))

    def test_the_correction_cites_the_true_lines(self):  # as_111_correction_miscited as_111_correction_dropped
        text = cited("26r", 75, 76)
        for words in ("- Düzeltme: `:10-11`'in \"bu sayfanın hiçbir maddesi yeni bir sıkılaştırma değildir\"i ve "
                      "`:45`'in \"kurulduğu gibi benimsendi\"si `:49-50` için tutmaz:",
                      "kurulan koşuda böyle bir kural yoktu; `:49-50` ve bu madde sıkılaştırmadır."):
            self.assertIn(words, text, words)
        self.assertTrue(cited("26r", 10).endswith("\"Kurulduğu gibi benimsendi\" Kurucu'nun"))
        self.assertTrue(cited("26r", 11).endswith("bu sayfanın hiçbir maddesi yeni bir sıkılaştırma değildir."))
        self.assertEqual(cited("26r", 12), "")  # the report's 26r:11-13 is one line off
        self.assertEqual(cited("26r", 45), "**İmaj** (seed-073 (d); kurulduğu gibi benimsendi).")
        self.assertNotIn("`:11-13`", cited("26r", 54, 80))

    def test_what_it_does_not_cover(self):
        # as_111_other_code_invalid as_111_signals_reached as_111_other_runs as_111_gate_reason
        text = cited("26r", 77, 80)
        for words in ("- Kapsamadığı: dili eksik olup başka bir kodla biten giriş (1'e çeviren sarmalayıcı, "
                      "yorumlayıcının 1'i) geçerlidir, kodu girdidedir (`26p:21-23`);",
                      "125 (`runner_fault`), sinyal (128+n), 124 ve öteki kodlar değişmez;",
                      "organ girişi olmayan koşular (lint, test, aday, yeniden koşu, mutasyon, nöbetçi, kırmızı kontrol) "
                      "ve `:49-53`'ün imaj ve lint aracı kuralları değişmez.",
                      "`entry_not_runnable` organ koşusunun dizindeki nedenidir, kapı nedeni ya da `cause` değildir."):
            self.assertIn(words, text, words)
        self.assertIn("Birimin lint aracı bir adaptere `26m:23-24`'ün söylediği gibi ulaşır", cited("26r", 52, 53))

    def test_appended_only_and_the_page_fits(self):  # as_111_answer_moved as_26r_line_moved
        lines = page("26r").splitlines()
        self.assertEqual(lines[52], "  sayfa onu değiştirmez.")  # 26r:53, as it was
        self.assertTrue(lines[44].startswith("**İmaj** (seed-073 (d)"))  # 26r:45, as it was
        self.assertTrue(lines[48].startswith("- Aşama 1'de organa özgü imaj yoktur;"))  # 26r:49, as it was
        self.assertEqual(lines[53], "")
        self.assertTrue(lines[54].startswith("**İmaj, devam: çalıştırılamayan giriş noktası**"))
        self.assertEqual(len(lines), 80)
        self.assertEqual([n for n, line in enumerate(lines[53:], 54) if len(line) > 120], [])
        self.assertEqual(len(page("26p").splitlines()), 80)  # full, not edited


class RecordsTest(unittest.TestCase):
    def test_the_register_row(self):  # as_e759_open as_e759_opus_adopted as_e759_not_tightened as_e759_origin_dropped
        # as_e759_line_269 as_e759_breach_replaced
        row = register_row("E759")
        for words in ("seed-111 (Kurucu raporu)", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "operatör kararı, sahibin yetkisiyle, sahibin gevşetmeme kuralı altında: Sonnet'in biçimi",
                      "`26r:54-80`", "(beyin `caa0d06`, `referee/runner/organs.py:76-77`, `organs.py:144-145`",
                      "**Sıkılaştırma** (sahibe bildirilir): koşunun kendi `status`'u `entry_not_runnable`'dır",
                      "Opus'un \"`runner.contained`'ın durumları değişmez, koşunun kendi durumu `ok` kalır\"ı "
                      "benimsenmedi:", f"\"{NOT_TAKEN}\" buraya işaret eder", "Gevşetme yok",
                      "`2ce0115` ile geri çekildi", "(yapımda `ok` kalıyordu, `test_organs.py:270`)",
                      "yalnız başka türlü `ok` olacak koşuda; durumu zaten `ok` olmayan koşunun durumu ve nedeni "
                      "(`breach:in_changed`, beyin `caa0d06` `contained.py:800-801`; `unreadable_output`; `limit_hit:*`; "
                      "`runner_fault` 126/127 ile gelmez) kalır, `entry_not_runnable` `reasons`'ta onlardan sonra "
                      "eklenir, ihlal gizlenmez (PR #47 incelemesi S1);"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| seed-111; seed-073; E733 | kapandı (tohum dönemi AS; organın girişinin 126'sı ve "
                                     "127'si geçerli değildir, sahibe bildirilir) |"))
        self.assertEqual(row.count("|"), 7)

    def test_this_entry_opens_with_its_first_task(self):
        # as_first_task_not_first as_changelog_unindexed as_index_unlisted as_owner_rule_unsaid as_both_panels_unsaid
        # as_111_answers_missing as_origin_unsaid as_tightening_unsaid
        log = changelog()
        entry = flat("\n".join(log).split("\n- 2.2 (2026-11-30, E759", 1)[1])
        self.assertIn("**İlk iş** (`25` 10b). Teslimden itibaren önyükleme hakeminin hiçbir denetimi kırmızı olmaz",
                      entry[:400])
        for words in ("Kurucu'nun bugünkü işi sürer, sırası `CHANGELOG-14`'ünkidir.",
                      "Sahibin kuralı: hiçbir şey gevşemez.", f"alınmayanın satırı \"{NOT_TAKEN}\" der.",
                      "Sıkılaştırma (sahibe bildirilir): çağrılmış organın girişinin her 126 ya da 127 çıkışı geçerli "
                      "olmayan koşudur, son nedeni `entry_not_runnable` (`ok` olacak koşunun `status`'u da), hiçbir şey "
                      "tutulmaz, `26p:21` "
                      "onlara ulaşmaz (`26r:54-80`, E759);",
                      # the report JSON no longer holds the first update: the name's origin is cited by commit
                      "Adın kökeni: beyin `caa0d06` (`referee/runner/organs.py:76-77`), `2ce0115` o yapımı geri çekti;",
                      "Opus ve Sonnet paneli, iki panelin madde satırları birleşik", "Gevşetme yok; sahip kararı gerekmez;",
                      "`26r:1-53` ve `26p` yer değiştirmedi."):
            self.assertIn(words, entry, words)
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("| `tohum/CHANGELOG-27.md` | Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Altıncı Kayıtları |", index)
        self.assertEqual(log[0], "# Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Altıncı Kayıtları")
        top = (TOHUM / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(top[8].startswith("- 2.2 (2026-11-30, E759; tohum dönemi AS,"))  # under epochs AU's and AT's entries
        self.assertTrue(top[8].endswith("`CHANGELOG-27.md`; başında **İlk iş**."))
        self.assertLessEqual(len(top), 70)  # AF's room
        self.assertLessEqual(len(log), 80)
        self.assertEqual(len((TOHUM / "CHANGELOG-26.md").read_text(encoding="utf-8").splitlines()), 80)  # it was full
        self.assertEqual([n for n, line in enumerate(log, 1) if len(line) > 120], [])
        answers = json.loads((BOOT / "reports" / "answers.json").read_text(encoding="utf-8"))["answers"]
        self.assertEqual([(a["id"], a["kind"]) for a in answers if a["changelog"] == "CHANGELOG-27"],
                         [(R111, "answered")])

    def test_every_item_of_seed_111_and_the_option_not_taken(self):
        # as_111_items_dropped as_111_soru1_unmarked as_111_neden_unmarked as_111_chosen_marked
        # as_111_attribution_swapped as_111_evidence_confirmed as_111_status_unsonnet
        rows = items(R111)
        self.assertEqual(list(rows), ["evidence_test", "dayanak", "kurulduğu gibi", "girdi", "(1) soru", "(1) ad",
                                      "(2) soru", "(2) kabuk", "(2) kırmızı", "testler", "güncelleme, yapım",
                                      "güncelleme, tutma", "güncelleme, keskin", "güncelleme, neden",
                                      "güncelleme, şimdiki yapım", "güncelleme, not", "açık madde",
                                      "inceleme S1"])
        for name in ("(1) soru", "güncelleme, neden"):
            self.assertIn(NOT_TAKEN, rows[name], name)
        for name in set(rows) - {"(1) soru", "güncelleme, neden"}:
            self.assertNotIn(NOT_TAKEN, rows[name], name)
        self.assertIn("\"durumlar değişmez, koşu `ok` kalır\" (Opus): " + NOT_TAKEN, rows["(1) soru"])
        self.assertIn("\"`runner.contained`'ın durumları değişmez\" (Opus): " + NOT_TAKEN, rows["güncelleme, neden"])
        self.assertIn("koşunun `status`'u odur, `reasons` onunla biter", rows["(1) soru"])
        self.assertIn("`status` `entry_not_runnable` (Sonnet);", rows["girdi"])
        self.assertIn("**her** biri (Opus ve Sonnet)", rows["(2) soru"])
        self.assertIn("`2ce0115`'in `CalledTest.test_an_entry_that_started_and_ended_126_or_127_is_a_valid_run`'ı "
                      "tersini tutar", rows["testler"])
        self.assertIn("kurulduğu gibi benimsendi: iki kod, kontrolünkinden sonra tek neden, `exit` durur, hiçbir şey "
                      "tutulmaz (`caa0d06`: `organs.py:76-77`, `:144-145`, `kos.py:333-335`; Opus ve Sonnet);",
                      rows["güncelleme, yapım"])
        # the report's 26r:11-13 is one line off, not confirmed
        self.assertIn("`26r:11-13` kaymıştır: cümle `26r:10-11`'de, İmaj'ın \"kurulduğu gibi\"si `:45`'te (Sonnet);",
                      rows["evidence_test"])
        self.assertNotIn("teyit edildi", rows["evidence_test"])
        self.assertIn("teyit edildi (`contained.py:153`, `:826`), emsal olarak benimsendi", rows["(2) kırmızı"])
        # review M1 and S1
        self.assertIn("(`test_organs.py:270`; Sonnet)", rows["güncelleme, yapım"])
        self.assertNotIn("`test_organs.py:269`", " ".join(changelog()))
        self.assertIn("sıkılaştırma (`26r:68-70`): o durum ve nedeni kalır, `entry_not_runnable` `reasons`'ta onlardan "
                      "sonra eklenir; `breach:in_changed` (beyin `caa0d06`, `contained.py:800-801`), `unreadable_output`, "
                      "`limit_hit:*`; `runner_fault` 126/127 ile gelmez; yalnız başka türlü `ok` olacak koşunun `status`'u "
                      "`entry_not_runnable`'dır; ihlal gizlenmez, hiçbir şey gevşemez.", rows["inceleme S1"])


if __name__ == "__main__":
    unittest.main()
