"""Seed epoch AT (2026-11-30): the report desk's answer to seed-112 (E760), under the owner's rule that nothing loosens.
A party's micro-feature enters `done_mf` when its rules and wiring are proven under the bootstrap referee; the "live" of
`26j:27-28` (MF8) and `26j:40-41` (MF9) is no condition of `done_mf` but is read at the party's (B), because party code
runs live only from the party's transfer. P1's (B) gains named MF8 and MF9 conditions (a tightening), with an unread
fact never a pass, who reads it, and the red path (revert, (A) again from the corrected SHA, `done_mf` does not shrink).
The re-timing is named. The answer is the new `tohum/26t` (only `spec/tohum` reaches the brain, `25` 10b, E180), with
pointers at the end of `26j:28` and of `26j:41` (`26j:40` ends mid-sentence; the MF9 bullet ends on `:41`); no 26j line
moves and its words stay. The seed's own `asama-1/13` gets an aligned pointer after its line 63. On `26t` every stage
page is cited by its rows or quoted words, read against the brain's copy at `6fe0f96` (which the seed CI cannot read:
the brain's `asama-1/06` row 5 says "Canlı koşuda kapı adayı reddeder", the seed's copy carries "(P1 MF9)" in it); every
`tohum` citation is read here. The options a panel proposed and the operator did not take are marked in CHANGELOG-28 and
point at the register. The trailing comment on a test names the mutants it kills (`local/mutate.py`)."""

import no_real_delays  # noqa: F401  (first: no test waits on a real delay, E751)
import json
import re
import unittest
from pathlib import Path

BOOT = Path(__file__).resolve().parents[1]
ROOT = BOOT.parents[1]
TOHUM = ROOT / "spec" / "tohum"
R112 = ("seed-112-mf9-is-done-when-its-reject-has-run-live-and-the-live-loop-gets-the-code-only-after-the-exit-that-"
        "needs-mf9-done")
NOT_TAKEN = "seçilmedi: operatör kararı (kayıt)"
NOT_DELIVERED = "seçilmedi: teslim edilmeyen sayfa (E180)"
PAGE = "26t-semalar-parti-bitisi-ve-b-kaniti.md"


def page(prefix: str) -> str:
    found = sorted(TOHUM.glob(f"{prefix}-*.md"))
    assert len(found) == 1, (prefix, found)
    return found[0].read_text(encoding="utf-8")


def stage1(prefix: str) -> str:
    [found] = sorted((ROOT / "spec" / "asama-1").glob(f"{prefix}-*.md"))
    return found.read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def cited(prefix: str, first: int, last: int | None = None) -> str:
    return flat("\n".join(page(prefix).splitlines()[first - 1:last or first]))


def register_row(eid: str) -> str:
    rows = (ROOT / "docs" / "eksik-kaydi.md").read_text(encoding="utf-8").splitlines()
    return next(line for line in rows if line.startswith(f"| {eid} |"))


def changelog() -> list[str]:
    return (TOHUM / "CHANGELOG-28.md").read_text(encoding="utf-8").splitlines()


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
    """The report's item rows in CHANGELOG-28, keyed by their label, each row flattened."""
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


class DoneAndLiveTest(unittest.TestCase):
    """`26t` (seed-112): a party MF's "done" and its live run, which is (B)'s evidence."""

    def test_the_page_is_a_tohum_page_and_fits(self):  # at_page_long at_stage_line_cited at_index_unlisted
        lines = page("26t").splitlines()
        self.assertEqual(lines[0], "# Şemalar, Devam: Parti MF'sinin Bitişi ve (B)'nin Canlı Kanıtı")
        self.assertRegex(lines[2], r"^Tarih: 2026-11-30 · Sürüm: 2\.2 · Durum: taslak · Sahibi: operatör$")
        self.assertLessEqual(len(lines), 80)
        self.assertEqual([n for n, line in enumerate(lines, 1) if len(line) > 120], [])
        # the brain's copies of the stage pages are the Founder's (E180): cited by row or by words, never by line
        self.assertNotRegex(page("26t"), r"asama-[0-9]/[0-9]+[a-z]?:[0-9]")
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn(f"| `tohum/{PAGE}` | {lines[0].removeprefix('# ')} | {lines[3].removeprefix('Okunma: ')} |", index)
        self.assertTrue((TOHUM / PAGE).is_file())

    def test_the_heading_names_the_decision(self):  # at_owner_rule_unsaid at_heading_owner at_tohum_prevails
        text = cited("26t", 9, 12)
        for words in ("`26j`'nin MF8 ve MF9 \"Bitti\" cümlelerinin okunuşu (rapor masası uzlaşısı (2026-11-30), seed-112; "
                      "operatör kararı, sahibin yetkisiyle, sahibin gevşetmeme kuralı altında; hiçbir şey gevşemez).",
                      "Aşama sayfaları satır numarasıyla değil, satırlarıyla ya da sözleriyle anılır: beyindeki "
                      "kopyaları Kurucu'nundur; aşama spec'i tohumla çelişirse tohum geçerlidir (`02:13`)."):
            self.assertIn(words, text, words)
        self.assertIn("Aşama spec'i tohumla çelişirse tohum geçerlidir;", cited("02", 13))

    def test_done_is_rules_and_wiring_and_live_is_b(self):
        # at_done_needs_live at_module_less_dropped at_live_before_exit at_live_is_done_condition at_order_miscited
        text = cited("26t", 15, 21)
        for words in ("- Bir partinin MF'si `done_mf`'e (`26c:12-14`, `26e:13`) kuralları ve bağlantısı önyükleme "
                      "hakeminde kanıtlanınca girer: testleri bildirilmiş ve yeşil, modülsüz kırmızısı (`asama-0/14` "
                      "\"Modülsüz kırmızı\"; `29b:73` \"modülsüz kırmızı her MF içindir\") ve rakip.",
                      "- Partinin kodu canlıya yalnız kendi aktarımıyla girer: (A), operatör aktarımı, (B)'de partinin "
                      "ilk okuyucusunun canlı koşusu (`02:46-49`, `02:80`, `01a:53-55`; `asama-1/13`'ün 2-4. adımları; "
                      "`26h:12-13`; `asama-1/06` \"Önce: P1 partisi\").",
                      "canlı koşusu `done_mf`'in koşulu değildir: partinin (B)'sinde okunur (aşağıda)."):
            self.assertIn(words, text, words)
        self.assertIn("`done_mf` geçerli aşamanın tablosuna göre bitmiş MF'lerin 1'den kesintisiz önekidir.",
                      cited("26c", 12, 14))
        self.assertIn("`done_mf` açık partinin MF'lerinin 1'den kesintisiz önekidir", cited("26e", 13))
        self.assertIn("modülsüz kırmızı her MF içindir", cited("29b", 73))
        self.assertIn("partinin mikro özellikleri bitince parti çıkış isteği (A), operatör aktarımı, (B)'de partinin ilk "
                      "okuyucusunun canlı koşusu.", cited("02", 46, 49))
        self.assertIn("Kabul edilen aday canlıya aşama ya da parti çıkışında, operatör aktarımıyla girer.", cited("02", 80))
        self.assertIn("partinin mikro özellikleri bitince (A), operatör aktarır, (B) partinin ilk okuyucusunu canlı koşar",
                      cited("01a", 53, 55))
        self.assertIn("Sıra: P1 partisi (MF12'ye kadar), (A), aktarım, (B);", cited("26h", 12, 13))
        # the seed's copy of asama-1/13's steps is the brain's word for word (checked at brain 6fe0f96)
        steps = flat(stage1("13"))
        self.assertIn("2. MF'ler bitince Kurucu parti çıkış isteğini yapar;", steps)
        self.assertIn("4. (B): döngü hakemi partinin ilk okuyucusunu canlı koşar; kırmızıysa operatör aktarımı geri alır.",
                      steps)

    def test_the_clauses_quoted_and_the_precedent(self):  # at_mf8_quote_wrong at_mf9_quote_wrong at_precedent_dropped
        text = cited("26t", 20, 25)
        for words in ("`26j:27-28`'in (MF8, \"her canlı devirde boş girdiyle koştuğunda\")",
                      "`26j:40-41`'in (MF9, \"ret canlı koştuğunda\")",
                      "- Emsal Aşama 0'dır: MF'leri önyükleme hakeminin koşusu yeşilken kapandı, gerçek koşuları "
                      "(B)'nindir (`asama-0/14`'ün \"Kum\" sütunu, ör. MF17 \"gerçeği (B)\", MF18 \"gerçeği #genesis\"; "
                      "`asama-0/10a`'nın #merge ve #ret satırları).",
                      "- MF9 bu kanıtla biter; MF10–MF12 önekte kendi testleriyle gelir (`26e:13`)."):
            self.assertIn(words, text, words)
        self.assertIn("her canlı devirde boş girdiyle koştuğunda biter", cited("26j", 27, 28))
        self.assertIn("ret canlı koştuğunda biter", cited("26j", 40, 41))

    def test_the_request_and_mf8_plainly(self):  # at_request_form_miscited at_mf8_letter_stands at_mf8_dropped
        text = cited("26t", 24, 29)
        for words in ("Eklenen her MF'yi kendi modülsüz kırmızısı, isteği kendi biçimi yargılar (`26c:14-17`; `29b:73` "
                      "\"Kendi başını adlandıran istek\"); nasılı Kurucu'nundur.",
                      "- **MF8, açıkça.** `26j:27`'nin harfiyle MF8'in 2026-11-21'den beri `done_mf`'teki yeri durmazdı: "
                      "kodunu hiçbir canlı devir koşmadı. Alınan okunuşla durur, MF9'unkiyle aynı nedenle."):
            self.assertIn(words, text, words)
        self.assertIn("Parti isteği aynı biçimdedir, `batch` alanıyla.", cited("26c", 14, 17))
        self.assertIn("**Kendi başını adlandıran istek** (E630)", cited("29b", 73))

    def test_the_second_branch_is_declined(self):  # at_second_branch_taken at_canary_widened
        text = cited("26t", 28, 29)
        self.assertIn("- İkinci yol reddedildi: bir partinin kodunu çıkışından önce canlı koşturan adım hiçbir sayfada "
                      "yoktur ve eklenmez; (B)'den önceki tek gerçek koşu `29b:73`'ün kanaryasıdır, yalnız "
                      "`runner.contained`.", text)
        self.assertIn("`python -m runner.contained run`'ı", cited("29b", 73))


class AtBTest(unittest.TestCase):
    """`26t`: where the live reject is still required, P1's (B) (a tightening; no check is lost)."""

    def test_the_step_and_the_record(self):  # at_tightening_unsaid at_step_not_b at_genesis_only at_authority_dropped
        text = cited("26t", 31, 34)
        for words in ("**Canlı ret (B)'de gereklidir** (sıkılaştırma, sahibe bildirilir: P1'in (B)'si MF8 ya da MF9 için "
                      "koşul adlandırmıyordu; hiçbir denetim düşmez).",
                      "- Adım: P1'in (B)'si. Aktarılmış ağacın devirlerinin `yaz` sonuçlarında, MF9'un okunduğu devir "
                      "dahil, okunur (`26j:33-34`); yetkili kayıt GitHub'daki koşu ve imzalı sonuçtur (`29y:10-11`)."):
            self.assertIn(words, text, words)
        self.assertIn("organ adlandırmayan aday `no_organ` ile reddedilir. Etkinleştirme (genesis) devri Aşama 0'ın "
                      "kuralını korur.", cited("26j", 33, 34))
        self.assertIn("yetkili kayıt GitHub'daki koşu ve imzalı sonuçtur.", cited("29y", 10, 11))

    def test_mf9_and_mf8_at_b(self):  # at_mf9_some_refused at_mf9_merge_allowed at_mf8_genesis_excluded at_mf8_rows_ok
        text = cited("26t", 35, 40)
        for words in ("o hazır adayların her biri nedenleri arasında `no_organ` ile reddedilir, hiçbiri merge olmaz.",
                      "- MF8 (\"her canlı devirde\": okunan her devir, genesis devri de): her devir `ok`'tur ve "
                      "`brain/state` boş girdiden `findings.jsonl` ya da `unresolved.jsonl` satırı almaz "
                      "(`26j:13-15`, `:27-28`)."):
            self.assertIn(words, text, words)
        self.assertIn("anahtar dosyanın adıdır (`findings.jsonl`, `unresolved.jsonl`)", cited("26j", 13, 15))

    def test_s2_an_empty_target_leaves_mf9_unread(self):  # at_s2_at_least_one_dropped at_s2_empty_green at_s2_empty_red
        # at_s2_b_green_early
        # review S2 (PR #48, a tightening): no vacuous pass; MF9 is read where every target has a ready candidate
        text = cited("26t", 35, 38)
        for words in ("- MF9, her hedefin en az bir hazır adayı olan genesis olmayan ilk devirde okunur:",
                      "Genesis olmayan bir devirde hazır adayı olmayan hedef için MF9 o devirde okunmamıştır, ne yeşil ne "
                      "kırmızıdır; okunmamış olgu geçti sayılmadığından her hedefin en az bir hazır adayı olan bir devir "
                      "okunana dek (B) yeşil değildir."):
            self.assertIn(words, text, words)

    def test_unread_is_never_a_pass_and_who_reads(self):  # at_unread_passes at_who_founder_only at_operator_later
        # at_s1_missing_green at_s1_missing_red at_s1_window_miscited at_s1_founder_reads_all
        # review S1 (PR #48, a tightening): the operator's read of the signed result decides (B)
        text = cited("26t", 41, 45)
        for words in ("- Okunmamış olgu hiçbir zaman geçti sayılmaz (`29j:67-68`'deki gibi).",
                      "- Kim: (B)'nin hükmü operatörün okumasıdır: operatör GitHub'daki imzalı sonucu aktarımda, "
                      "aktarımın gününde okur.",
                      "Kurucu sonraki oturumunda dosyasının hâlâ tuttuğunu okur (`29y`) ve her zamanki yolla bildirir "
                      "(`26l`).",
                      "Dosya en yeni koşuları tutar (`29y:14`): dosyasında olmayan devri Kurucu okunmamış diye bildirir; "
                      "o devir hiçbir zaman geçti, tek başına da kırmızı sayılmaz."):
            self.assertIn(words, text, words)
        self.assertIn("okunmamış olgu kendi kuralını ve sonraki her kuralı söylenmemiş bırakır, geçti sayılmaz.",
                      cited("29j", 67, 68))
        self.assertIn("`main`'deki en yeni üç koşusunu okur", cited("29y", 14))

    def test_the_red_path(self):
        # at_red_no_revert at_red_unread_dropped at_red_new_a_unsaid at_done_mf_shrinks at_red_merge_dropped
        # at_withdrawn_named_wrong
        text = cited("26t", 46, 49)
        for words in ("- Kırmızı (bir merge, `no_organ`'sız bir ret, bir MF8 satırı, `ok` olmayan bir devir, operatörün "
                      "okumadığı bir olgu): (B) kırmızıdır, operatör aktarımı geri alır (`asama-1/13`'ün 4. adımı: \"kırmızıysa "
                      "operatör aktarımı geri alır\");",
                      "Kurucu kusuru kanıtıyla adlandırır ve düzeltilmiş SHA'dan (A)'yı yeniden ister (`29b:73`);",
                      "`done_mf` küçülmez (bitmiş MF'yi bildirmeyen push `done_mf_withdrawn:MF<k>` ile reddedilir)."):
            self.assertIn(words, text, words)
        self.assertIn("düzeltilmiş SHA (A)'yı yeniden ister", cited("29b", 73))
        code = (BOOT / "snowball_bootstrap" / "cli.py").read_text(encoding="utf-8")
        self.assertIn('pre += [f"done_mf_withdrawn:MF{k}" for k in sorted(accepted_done - declared)]', code)

    def test_the_organ_half_and_its_reader(self):  # at_organ_half_live_in_p1 at_mf5_closes_anyway at_t55_dropped
        # at_brain_line_miscited
        text = cited("26t", 50, 53)
        for words in ("- MF9'un organ adlı yarısının (`organ_not_listed:<id>`, `accept` satırı) P1'de canlı koşusu yoktur.",
                      "İlk canlı okuyucusu Aşama 1 MF5'in kırmızı testidir (`asama-1/06`'nın 5. satırı: \"Canlı koşuda "
                      "kapı adayı reddeder\", \"bu ret bu satırın kırmızı testidir\"; `26j:79`): o aday merge olursa ya "
                      "da başka bir nedenle reddedilirse MF5 kapanmaz.",
                      "O zamana dek onu test 55 işte tutar (beyin `6fe0f96`, `referee/tests/test_allowlist.py:739-740`)."):
            self.assertIn(words, text, words)
        self.assertIn("MF5'in kırmızı testi (`asama-1/06:21-22`)", cited("26j", 79))
        self.assertIn("bu ret bu satırın kırmızı testidir", flat(stage1("06")))
        self.assertNotIn("kurulduğu gibi", flat(page("26t")))  # evidence, not an "adopted as built" clause

    def test_what_it_does_not_cover(self):  # at_stage1_mfs_covered at_gate_defect_now at_exit_batch_covered
        text = cited("26t", 55, 58)
        for words in ("**Kapsamadığı.** Aşama 1'in kendi MF'leri (aktarılmış hakem üzerinden canlı koşuyla kapanırlar, "
                      "`asama-1/06`'nın girişi); MF10–MF12'nin bitiş koşulları (canlı maddeleri yoktur); Aşama 1 çıkış "
                      "partisi; P2, P3;",
                      "(B)'den sonra bulunan bir kapı kusuru (şerit yazarı düzeltir, sonraki aktarımda canlıdır: "
                      "`01a:59-61`, `02:74-80`); MF8'in ilk gerçek girdisi (Aşama 1 MF1, `26j:27-28`)."):
            self.assertIn(words, text, words)
        self.assertIn("aktarılmış kodun değişikliğini şerit yazarı yazar (`29`)", cited("01a", 59, 61))
        self.assertIn("aktarılmış hakem üzerinden `brain/integration`'da bir canlı koşuyla kapanır", flat(stage1("06")))

    def test_the_declined_options(self):  # at_exception_taken at_nine_without_b at_provisional_taken at_canary_taken
        # at_exception_reaches_batch
        text = cited("26t", 60, 64)
        for words in ("**Reddedilenler.** `26j:40`'ı harfiyle tutup sahip istisnası istemek: karşılanamaz ve istisna bir "
                      "aşamanın çıkış koşulunundur (`02:51-53`), bir partinin `not_all_micro_features_done`'una ulaşmaz.",
                      "9'u (B) koşulu yazmadan eklemek: düşen denetim, yani gevşetme.",
                      "Geçici bir durum ya da MF8'i çıkarmak: böyle durum yoktur, `done_mf` küçülmez.",
                      "Aşama 1 MF5'i ya da MF6'yı öne almak: P1'in (B)'sinden sonradırlar (`26h:12-15`).",
                      "(A)'da canlı bir iş kanaryası: gerek yoktur, test 55 işi koşar."):
            self.assertIn(words, text, words)
        self.assertIn("**Sahip istisnası.** Bir çıkış koşulu aşamasında ne ölçülebiliyor ne geçebiliyorsa", cited("02", 51))
        self.assertIn("MF5'i `candidate.publish` ve MF6'sı izin listesi girişi", cited("26h", 13, 15))

    def test_the_retiming_is_named(self):  # at_retiming_unnamed at_retiming_loosens at_words_changed at_log_edited
        text = cited("26t", 66, 69)
        for words in ("**Yeniden zamanlama, adıyla** (sahibe bildirilir). (A) canlı ret görülmeden geçebilir; (B)'deki "
                      "bir hata tutulan bir çıkış yerine bir aktarımın geri alınmasına mal olur.",
                      "Gevşetme değildir: harfi koşul hiçbir zaman karşılanamazdı ve hiçbir kod onu okumadı; sayfalar her "
                      "partinin canlı koşusunu zaten (B)'ye koyar.",
                      "`26j:27-28` ve `:40-41`'in sözleri durur; `CHANGELOG-18:55-59` bir günlüktür, değişmez."):
            self.assertIn(words, text, words)
        log18 = (TOHUM / "CHANGELOG-18.md").read_text(encoding="utf-8").splitlines()
        self.assertIn("MF9'un kendi kanıtı canlı rettir", log18[57])  # CHANGELOG-18:58, as it was
        self.assertEqual(len(page("26t").splitlines()), 69)


class PointersTest(unittest.TestCase):
    """The in-line pointers on `26j` (precedent `26h:44`) and the seed's own `asama-1/13`."""

    def test_the_26j_pointers(self):  # at_pointer_28_missing at_pointer_41_missing at_pointer_mid_sentence
        # at_26j_words_changed
        lines = page("26j").splitlines()
        self.assertEqual(len(lines), 80)
        self.assertEqual(lines[26], "- **Bitti.** MF8, `yaz`'a bağlandığında ve her canlı devirde boş girdiyle "
                                    "koştuğunda biter; ilk gerçek girdi Aşama 1")
        self.assertEqual(lines[27], "  MF1'dir. Okunuşu: `26t` (seed-112).")
        # 26j:40 ends mid-sentence ("ilk gerçek `accept` satırı" / "Aşama 1 MF5/MF6'dadır"): its bullet ends on :41
        self.assertEqual(lines[39], "- **Bitti.** MF9, kuralları ve bağlantısı kanıtlandığında ve ret canlı koştuğunda "
                                    "biter; ilk gerçek `accept` satırı")
        self.assertEqual(lines[40], "  Aşama 1 MF5/MF6'dadır. seed-087'nin kalanları sayfanın sonundadır. \"Bitti\"nin "
                                    "okunuşu: `26t` (seed-112).")
        self.assertEqual(flat(page("26j")).count("`26t` (seed-112)"), 2)
        self.assertTrue(lines[29].startswith("**İzin listesi, MF9**"))  # no line moved
        self.assertTrue(lines[42].startswith("**Kapalı kapının reddi**"))
        self.assertTrue(lines[78].startswith("- **(iv)**"))
        self.assertTrue(cited("26h", 44).endswith("P1 MF4'ün modülünde (`harness/score.py`) kalır (`26s`)."))  # precedent

    def test_the_seed_copy_of_asama_1_13_is_aligned(self):  # at_seed13_line_moved at_seed13_unaligned
        lines = stage1("13").splitlines()
        self.assertEqual(len(lines), 66)
        self.assertTrue(lines[62].endswith("28 (`lock.check`: önyükleme hakeminin aşama kapısı `setup/stage.json`)."))
        self.assertEqual(lines[63], "")
        self.assertEqual(flat("\n".join(lines[64:])),
                         "**P1'in (B)'si ve \"Bitti\"** (seed-112): P1 MF8'in ve MF9'un \"Bitti\" cümlesindeki canlı koşu "
                         "`done_mf`'in koşulu değildir, P1'in (B)'sinde okunur (4. adım); bağlayan `tohum/26t`'dir, tohum "
                         "teslimi bu sayfayı taşımaz (E180).")
        log = flat((ROOT / "spec" / "asama-1" / "CHANGELOG.md").read_text(encoding="utf-8"))
        self.assertIn("- 2.2 (2026-11-30, E760; tohum dönemi AT, seed-112'ye rapor masası uzlaşısı): §1.13'ün sonunda "
                      "P1'in (B)'si ve \"Bitti\"", log)
        self.assertIn("Tohum teslimi bu sayfaları taşımaz (E180); bağlayan `tohum/26t`'dir", log)


class RecordsTest(unittest.TestCase):
    def test_the_register_row(self):  # at_e760_open at_e760_retiming_unsaid at_e760_opus_unmarked at_e760_e180_unsaid
        # at_e760_tightening_unsaid at_e760_s1_dropped at_e760_s2_dropped
        row = register_row("E760")
        for words in ("seed-112 (Kurucu raporu)", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "yerde operatör kararı, sahibin yetkisiyle, sahibin gevşetmeme kuralı altında", "yeni `26t`",
                      "**Sıkılaştırma** (sahibe bildirilir; P1'in (B)'si MF8 ya da MF9 için koşul adlandırmıyordu)",
                      "**Yeniden zamanlama, adıyla** (sahibe bildirilir)", "okunmamış olgu geçti sayılmaz",
                      f"\"{NOT_TAKEN}\" buraya işaret eder", f"\"{NOT_DELIVERED}\"",
                      "tohum teslimi aşama sayfalarını taşımaz (E180)", "Gevşetme yok",
                      "Opus'un `26h:74-80`'i benimsenmedi (yedi satır, birleşik (B) koşullarına yetmez)",
                      "PR #48 incelemesi (sıkılaştırma, hiçbir şey gevşemez): S1, (B)'nin hükmü operatörün GitHub'daki "
                      "imzalı sonucu okumasıdır",
                      "S2, MF9 her hedefin en az bir hazır adayı olan genesis olmayan ilk devirde okunur, hazır adayı "
                      "olmayan hedefin devri MF9'u okumaz (ne yeşil ne kırmızı), (B) öyle bir devir okunana dek yeşil "
                      "değildir (`26t:33-38`)"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| seed-112; E750 | kapandı (tohum dönemi AT; parti MF'sinin canlı koşusu "
                                     "(B)'dedir, P1'in (B)'si MF8'i ve MF9'u okur, sahibe bildirilir) |"))
        self.assertEqual(row.count("|"), 7)

    def test_this_entry_opens_with_its_first_task(self):
        # at_first_task_not_first at_changelog_unindexed at_index_cl_unlisted at_both_panels_unsaid at_112_answers_missing
        # at_entry_retiming_unsaid
        log = changelog()
        entry = flat("\n".join(log).split("\n- 2.2 (2026-11-30, E760", 1)[1])
        self.assertIn("**İlk iş** (`25` 10b). Teslimden itibaren önyükleme hakeminin hiçbir denetimi kırmızı olmaz",
                      entry[:400])
        for words in ("Kurucu'nun bugünkü işi P1'in çıkış isteğidir (`00g:75-77`);", "Sahibin kuralı: hiçbir şey gevşemez.",
                      "Sıkılaştırma (sahibe bildirilir): P1'in (B)'si MF8'in ve MF9'un koşullarını okur.",
                      "Yeniden zamanlama, adıyla (sahibe bildirilir): (A) canlı ret görülmeden geçebilir",
                      "gevşetme değildir: harfi koşul karşılanamazdı, hiçbir kod onu okumadı",
                      "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "`26j`'nin satırları yer değiştirmedi; `CHANGELOG-18:55-59` değişmedi."):
            self.assertIn(words, entry, words)
        self.assertIn("parti çıkış isteğini", flat(stage1("13")))
        self.assertIn("sayfaların adlandırdığı yol P1'in çıkış isteğidir", cited("00g", 75, 77))
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("| `tohum/CHANGELOG-28.md` | Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Yedinci Kayıtları |", index)
        self.assertEqual(log[0], "# Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Yedinci Kayıtları")
        top = (TOHUM / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(top[7].startswith("- 2.2 (2026-11-30, E760; tohum dönemi AT,"))  # under epoch AU's entry
        self.assertTrue(top[7].endswith("`CHANGELOG-28.md`; başında **İlk iş**."))
        self.assertLessEqual(len(top), 70)  # AF's room
        self.assertLessEqual(len(log), 80)
        self.assertEqual(len((TOHUM / "CHANGELOG-27.md").read_text(encoding="utf-8").splitlines()), 80)  # it was full
        # the report's id alone is wider than 120 columns; every other line fits
        self.assertEqual([n for n, line in enumerate(log, 1) if len(line) > 120 and R112 not in line], [])
        answers = json.loads((BOOT / "reports" / "answers.json").read_text(encoding="utf-8"))["answers"]
        self.assertEqual([(a["id"], a["kind"]) for a in answers if a["changelog"] == "CHANGELOG-28"],
                         [(R112, "answered")])

    def test_every_item_of_seed_112_and_the_options_not_taken(self):
        # at_112_items_dropped at_112_opus_place_unmarked at_112_sonnet_place_unmarked at_112_chosen_marked
        # at_112_mf8_letter at_112_second_taken at_112_correction_dropped at_112_log_unread at_s1_cl_row_dropped
        # at_s2_cl_row_dropped at_s2_cl_vacuous
        rows = items(R112)
        self.assertEqual(list(rows), ["evidence_test", "dayanak", "girdi, yapım", "girdi, kırmızı", "girdi, done_mf",
                                      "girdi, döngü koşuları", "girdi, çember", "harfiyle", "beklenen", "gözlenen (a)",
                                      "gözlenen (b)", "bu beyin", "kendi eksiği", "alınmayan okunuş", "lehine (a)",
                                      "lehine (b)", "lehine (c)", "aleyhine", "(1) birinci yol", "(1) ikinci yol",
                                      "(2) cümle", "(2) MF8", "cevaba dek", "cevaptan sonra", "inceleme S1",
                                      "inceleme S2"])
        self.assertIn("(B)'nin hükmü operatörün GitHub'daki imzalı sonucu okumasıdır, kırmızı yapan okunmamış olgu "
                      "onunkidir; Kurucu dosyasının tuttuğunu okur, dosyasında olmayan devri (`29y:14`) okunmamış diye "
                      "bildirir, geçti ya da tek başına kırmızı saymaz; hiçbir şey gevşemez", rows["inceleme S1"])
        self.assertIn("MF9 her hedefin en az bir hazır adayı olan genesis olmayan ilk devirde okunur; hazır adayı olmayan "
                      "hedefin devri MF9'u okumaz, ne yeşil ne kırmızıdır, (B) öyle bir devir okunana dek yeşil değildir; "
                      "hiçbir şey gevşemez.", rows["inceleme S2"])
        for name in ("(1) birinci yol", "(2) cümle"):
            self.assertIn(NOT_TAKEN, rows[name], name)
        for name in set(rows) - {"(1) birinci yol", "(2) cümle"}:
            self.assertNotIn(NOT_TAKEN, rows[name], name)
            self.assertNotIn(NOT_DELIVERED, rows[name], name)
        self.assertIn("Opus'un yeri `26h:74-80`: " + NOT_TAKEN, rows["(1) birinci yol"])
        self.assertIn("`26h:74-80` (Opus): " + NOT_TAKEN, rows["(2) cümle"])
        self.assertIn("`asama-1/13`'ün sonu (Sonnet): " + NOT_DELIVERED, rows["(2) cümle"])
        self.assertIn("okunuşu `26t`'dedir, işaret `26j:28`'in ve `:41`'in sonundadır (`:40` cümlenin ortasında biter;",
                      rows["(2) cümle"])
        self.assertIn("alınan okunuşla durur, harfiyle durmazdı (Opus ve Sonnet)", rows["(2) MF8"])
        self.assertIn("reddedildi: hiçbir sayfada yoktur, eklenmez;", rows["(1) ikinci yol"])
        self.assertIn("düzeltme: MF9'un reddinin ilk canlı okuyucusu Aşama 1 MF5'tir (`asama-1/06`'nın 5. satırı, "
                      "`26j:79`)", rows["alınmayan okunuş"])
        self.assertIn("kurulduğu gibi benimsenen madde yoktur (Opus ve Sonnet)", rows["alınmayan okunuş"])
        self.assertIn("günlüğü yalnız oturum okur, raporun sözüne dayanıldı (Opus ve Sonnet)", rows["evidence_test"])
        self.assertIn("raporun sözüne dayanıldı (Opus ve Sonnet)", rows["girdi, döngü koşuları"])
        self.assertIn("yeniden koşulmadı;", rows["girdi, kırmızı"])
        # delivered pages cite asama-1/13 by its rows: the brain's copy of asama-1 is the Founder's (E180)
        self.assertNotRegex("\n".join(changelog()), r"asama-[0-9]/[0-9]+[a-z]?:[0-9]")


if __name__ == "__main__":
    unittest.main()
