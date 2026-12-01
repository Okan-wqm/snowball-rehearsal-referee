"""Seed epoch AP (2026-11-28): the report desk's answers to seed-107 (E754) and seed-108 (E755), under the owner's
decision that nothing loosens (E756). seed-107: the read of closed pull requests is one spelling of one GET, head
`brain/c/<id>` and base `brain/integration` only (L-AM2 narrowed, a tightening); `pull_closed` has no time bound and
the built refusal stands, in the genesis cycle too. seed-108: `26f:17-18` stays strict for every new revert row; rows
written before the transfer that installs a referee writing `head_sha` are read as written; the head after the last
such row is not judged by shape (`13` holds); the toy's new genesis is planned at that transfer. The answers are
appended to `25a` (65-80) and `29u` (47-61); no cited line moves. Every fact is cited `page:line` and each citation is
read here; the brain's lines are cited at the brain commit the page names (the brain is not read here). The trailing
comment on a test names the mutants it kills (`local/mutate.py`)."""

import no_real_delays  # noqa: F401  (first: no test waits on a real delay, E751)
import json
import unittest
from pathlib import Path

BOOT = Path(__file__).resolve().parents[1]
ROOT = BOOT.parents[1]
TOHUM = ROOT / "spec" / "tohum"
R107 = "seed-107-the-read-of-closed-pull-requests-has-no-named-route-and-pull-closed-has-no-bounds"
R108 = "seed-108-a-revert-row-the-transferred-referee-wrote-without-head-sha-has-no-rule"
DECLINED = "reddedildi: sahibin gevşetmeme kararı (kayıt)"
GIRIS = 'giriş ve vaatler, "hiçbir şey kırmızı değil"'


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
    return (TOHUM / "CHANGELOG-25.md").read_text(encoding="utf-8").splitlines()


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
    """The report's item rows in CHANGELOG-25, keyed by their label (the words before the first ` (` or `:`)."""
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
        keyed[label(row)] = row
    return keyed


class RevertRowTest(unittest.TestCase):
    """`25a:65-80` (seed-108): the revert row the transferred referee wrote without `head_sha`."""

    def test_new_rows_stay_strict_and_old_rows_are_read_as_written(self):
        # ap_108_schema_adopted ap_108_e1ee6a1_accepted ap_108_rows_repaired ap_108_point_last
        text = cited("25a", 65, 80)
        for words in ("**Aktarılmış hakemin `head_sha`'sız geri alma satırı** (rapor masası uzlaşısı (2026-11-28), "
                      "seed-108; sıkılaştırma, hiçbir şey gevşemez).",
                      "`26f:17-18` her yeni geri alma satırında olduğu gibidir: `payload {merge_sha, head_sha}`, ikisi de "
                      "zorunlu; `head_sha`'yı isteğe bağlı yapan şema reddedildi (beyin `e1ee6a1`'in reddi durur).",
                      "**Eski satır:** `head_sha` yazan bir hakemi kuran kabul edilmiş aktarımdan önce yazılmış "
                      "`{merge_sha}` geri alma satırı yazıldığı gibi okunur: defter yalnız eklemedir (`01b:33`, "
                      "`13:70-72`), satır onarılmaz, yeni alan yoktur.",
                      "O aktarım, defterin son genesis satırının adlandırdığı aktarım satırından (`import_line_sha256`) "
                      "sonra başka bir `referee_tree_sha256` taşıyan ilk `setup/imports.jsonl` satırıdır;"):
            self.assertIn(words, text, words)
        self.assertIn("`payload {merge_sha, head_sha}`; aynı satır biçimi", cited("26f", 17, 18))
        self.assertIn("Yalnız ekleme: önceki satırlar bayt düzeyinde aynı", cited("01b", 33))
        self.assertTrue(cited("13", 70, 72).startswith("- **Silme yoktur, emeklilik vardır.**"))
        self.assertIn("`setup/imports.jsonl`'un son aktarım satırının", cited("26d", 39))  # the field's sense

    def test_the_cut_off_fails_closed(self):
        # ap_108_after_point_conforms ap_108_equal_ts_legacy ap_108_not_strictly_before ap_108_no_point_open
        # (review M1): legacy only strictly before the point; no point, no legacy row
        text = cited("25a", 69, 72)
        for words in ("eski satırın `ts`'i onunkinden kesin olarak öncedir.",
                      "Böyle bir satır yoksa hiçbir `head_sha`'sız satır eski değildir ve uymaz; `ts`'i o satırınkine "
                      "eşit ya da sonra olan da uymaz."):
            self.assertIn(words, text, words)
        for open_ended in ("sınır açık", "yoksa her", "sonra değildir", "da uyar"):
            self.assertNotIn(open_ended, cited("25a", 65, 80), open_ended)

    def test_the_head_is_not_judged_by_shape_and_the_toy_gets_a_planned_genesis(self):
        # ap_108_shape_granted ap_108_13_loosened ap_108_no_genesis ap_108_25a_miscited ap_108_outcome_not_break
        # ap_108_cause_misnamed ap_108_tag_unnamed ap_108_copy_touched
        text = cited("25a", 65, 80)
        for words in ("Son eski satırdan sonraki baş biçimle yargılanmaz: eski satır başı kimlikle adlandırmaz ve "
                      "`13:50-58` olduğu gibi tutar (E637).",
                      "Bugünkü oyuncakta bir aktarımdan sonra `çek`'in sonucu `13`'ün zincir kırığıdır: beyin `0d896f0` "
                      "onu şemayla verir; eski satır için şemanın yerini bu okuma alır, sonuç aynıdır, gevşetme değildir.",
                      "**Oyuncağın yeni genesis'i planlıdır**, yalnız oyuncakta: `head_sha` yazan hakemi kuran aktarımda "
                      "(P1 aktarımı) `25a:25-33`'ün arşivi (`<aktarım>` P1 aktarım satırının `row_hash`'idir) ve silmesi, "
                      "sonra yeni defterin ilk genesis'i (`25a:38-39`); kopyaya dokunulmaz: defterinde geri alma satırı "
                      "yoktur, dalları ne arşivlenir ne silinir."):
            self.assertIn(words, text, words)
        for wrong in ("biçimle yargılanır", "kusur değildir", "(3) **Yeniden aktarım"):
            self.assertNotIn(wrong, text, wrong)
        self.assertTrue(cited("13", 50).startswith("- **Zincir kırığı sert duruştur.**"))
        self.assertTrue(cited("13", 58).endswith("bu kırığı (B)'de yalnız `25a` Başarısızlık onarır."))
        self.assertIn("`head_sha`'sı (`26d`, `26f`)", cited("13", 53, 54))
        self.assertTrue(cited("25a", 25).startswith("**Başarısızlık.**"))
        self.assertIn("(1) **Arşiv.**", cited("25a", 26))
        self.assertIn("`refs/tags/arsiv/<aktarım>/<dal>` etiketine yazar; `<aktarım>` başarısız aktarım satırının "
                      "`row_hash`'idir", cited("25a", 26, 27))
        self.assertIn("(2) **Silme.**", cited("25a", 29))
        self.assertIn("(3) **Yeniden aktarım.**", cited("25a", 34))  # not part of the planned genesis
        self.assertIn("(B) iki hedefte yeni bir defterin ilk genesis'inden satır 7'deki gibi koşar", cited("25a", 38, 39))

    def test_the_live_facts(self):  # ap_108_count_wrong ap_108_copy_has_rows ap_108_tree_wrong
        text = cited("25a", 65, 80)
        for words in ("Olgu (2026-11-28): oyuncağın defterinde 44 `head_sha`'sız geri alma satırı vardır (satır 41–1245, "
                      "hepsi provanın merge'ünü geri alır);",
                      "hepsini `setup/imports.jsonl`'un ilk satırının (2026-11-19T08:58:57Z) aktardığı ağaç `81209a04…` "
                      "yazdı, `26f:18`'in `head_sha`'sından önce.",
                      "kopyaya dokunulmaz: defterinde geri alma satırı yoktur,"):
            self.assertIn(words, text, words)

    def test_appended_only_and_the_page_fits(self):  # ap_108_answer_moved ap_25a_line_moved
        lines = page("25a").splitlines()
        self.assertEqual(lines[62], "döngü dışı işidir (`28`).")  # 25a:63, as it was
        self.assertTrue(lines[55].startswith("**Mühürlü depo (K5 ön koşulu, `03`).**"))  # 25a:56, as it was
        self.assertEqual(lines[63], "")
        self.assertTrue(lines[64].startswith("**Aktarılmış hakemin `head_sha`'sız geri alma satırı**"))
        self.assertEqual(len(lines), 80)
        self.assertEqual([n for n, line in enumerate(lines[63:], 64) if len(line) > 120], [])
        self.assertNotIn("silinmez", page("25a"))


class ClosedPullTest(unittest.TestCase):
    """`29u:47-61` (seed-107): the read of closed pull requests and `pull_closed`'s bounds."""

    def test_one_route_one_head_family_one_base(self):
        # ap_107_page_size ap_107_fork_listed ap_107_guard_wide ap_107_loosened ap_107_commit_route_meant
        # ap_107_brain_miscited
        text = cited("29u", 47, 61)
        for words in ("**Kapalı PR'ların okuması** (rapor masası uzlaşısı (2026-11-28), seed-107; yol ve taban kurulduğu "
                      "gibi benimsendi, beyin `0d896f0`, bir sıkılaştırmayla).",
                      "`01b:78`'in kapalı PR okuması yazarın korumasında tek GET'tir, yalnız bu yazımla: "
                      "`GET pulls?state=closed&head=<sahip>:brain/c/<id>&base=brain/integration&per_page=100`;",
                      "`<sahip>` yapılandırılmış reponun sahibidir (bir çatalın dalı listelenmez), `<id>` aday kimliğidir.",
                      "Koruma kapalı okumayı yalnız baş `brain/c/<id>` ve taban `brain/integration` için kabul eder; başka "
                      "sorgu, baş ya da taban reddedilir (yapım `brain/` altındaki her iki dalı alır: "
                      "`referee/target/write.py:16-18`, `:262`).",
                      "**L-AM2 daraldı** (bir sıkılaştırma, sahibe bildirilir): `01b:78`'in L-AM2'ye bağladığı okuma bu "
                      "tek yazımdır; yazma, merge ve ref kuralı değişmez.",
                      "L-AM2'nin `GET commits/<sha>/pulls`'u bu okuma değildir: GitHub'ın belgesine göre birleşmeden "
                      "kapatılmış PR'ı listelemez; açık PR'ların okuması kalır (`07:78`)."):
            self.assertIn(words, text, words)
        self.assertNotIn("Gevşetme L-AP", text)
        self.assertIn("Görmek yazarın korumasında kapalı PR'ların bir okumasını ister (yalnız GET; L-AM2, `07`).",
                      cited("01b", 78))
        self.assertIn("**Gevşetme L-AM2** (sahibe bildirilir): yazarın korumasına okuma yolu `GET commits/<sha>/pulls` "
                      "eklendi", cited("07", 78))

    def test_what_counts_and_no_time_bound(self):
        # ap_107_outage_a_reject ap_107_closer_read ap_107_time_bound ap_107_genesis_exempt ap_107_refusal_lifted
        # ap_107_id_reused ap_107_activate_miscited
        text = cited("29u", 47, 61)
        for words in ("Sayılan öğe GitHub'ın `closed` ve `merged_at` `null` diye listelediği PR'dır; sayılanı olmayan tam "
                      "sayfa (100) bir okuma hatasıdır, devrin kesintisi (kurulduğu gibi benimsendi), ret değildir; ikinci sayfa "
                      "okunmaz.",
                      "Kimin, ne zaman ve neden kapattığı okunmaz.",
                      "**Zaman sınırı yoktur:** `pull_closed` o baştan o tabana birleşmeden kapatılmış her listelenen PR'ı, "
                      "ne zaman açıldığına bakmadan sayar, genesis devrinde de (etkinleştirme D5'in merge'ünü kesimden önce "
                      "okur, beyin `referee/activate.py:270`); kurulan ret durur.",
                      "PR'ı birleşmeden kapatılmış aday kimliği bir genesis'ten sonra da kullanılmıştır: sonraki denemeye "
                      "üretici yeni bir kimlik verir (kimlik, üreticinin yazdığı `candidates/<id>/` yolundaki addır, "
                      "`26p:37-39`)."):
            self.assertIn(words, text, words)
        for loosened in ("created_at", "son genesis'ten beri", "son genesis'ten sonra"):
            self.assertNotIn(loosened, text)
        self.assertNotIn("`28:51-56`", text)  # review S3: 28:51-56 names a failed write, not a read's answer
        self.assertIn("kimlik aynı zamanda `brain/c/<id>` dalının adıdır", cited("26p", 39))
        self.assertIn("`candidates/<id>/package.json`", cited("26p", 37))

    def test_appended_only_and_the_page_fits(self):  # ap_107_answer_moved ap_29u_line_moved
        lines = page("29u").splitlines()
        self.assertEqual(lines[44], "yargılanmaz, içeriği sonraki push'la gelir.")  # 29u:45, as it was
        self.assertTrue(lines[42].startswith("**Geçiş.** Kararın öncesinde"))  # 29u:43, as it was
        self.assertEqual(lines[45], "")
        self.assertTrue(lines[46].startswith("**Kapalı PR'ların okuması**"))
        self.assertEqual(len(lines), 72)  # epoch AR appended 62-72 (seed-109)
        self.assertEqual([n for n, line in enumerate(lines[45:], 46) if len(line) > 120], [])


class RecordsTest(unittest.TestCase):
    def test_the_register_rows(self):
        # ap_e754_open ap_e754_not_narrowed ap_e755_open ap_e755_shape_kept ap_e756_open ap_e756_adopted ap_e755_fail_open
        row = register_row("E754")
        for words in ("seed-107 (Kurucu raporu)", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "sahibin gevşetmeme kararı altında", "`29u:47-61`",
                      "**L-AM2 daraldı** (sıkılaştırma, sahibe bildirilir): `01b:78`'in L-AM2'ye bağladığı okuma (E748) "
                      "bu tek yazımdır", "Zaman sınırı yoktur: kurulan ret durur, genesis devrinde de",
                      "(gevşetme L-AP1 Opus, L-AP2 Sonnet) reddedildi (E756)", "Gevşetme yok"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| kapandı (tohum dönemi AP; L-AM2 daraldı, sahibe bildirilir) |"))
        row = register_row("E755")
        for words in ("seed-108 (Kurucu raporu)", "`25a:65-80`", "`e1ee6a1`'in reddi durur",
                      "Son eski satırdan sonraki baş biçimle yargılanmaz, `13:50-58` olduğu gibi tutar (E637).",
                      "Biçimle yargılama (Opus (a'), Sonnet L-AP3) reddedildi (E756).", "Oyuncağın yeni genesis'i",
                      "eşit ya da sonraki `head_sha`'sız satır uymaz, böyle bir satır yoksa hiçbir `head_sha`'sız satır "
                      "eski değildir ve uymaz", "yalnız oyuncakta", "`0d896f0` onu şemayla verir"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| kapandı (tohum dönemi AP; oyuncağın yeni genesis'i P1 aktarımında planlı) |"))
        row = register_row("E756")
        for words in ("Reddedilen gevşetmeler (seed-107, seed-108)", "(gevşetme L-AP1 Opus, L-AP2 Sonnet)",
                      "(Opus (a'), Sonnet L-AP3;", "rapor masası uzlaşısı ve PR #45 incelemesi üçünü de reddetti ve gevşetmeyen "
                      "seçeneği aldı", "(3) Eski satırın noktası yokken sınırın açık olması",
                      f"\"{DECLINED}\" buraya işaret eder"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| kapandı (tohum dönemi AP; reddedildi) |"))
        for eid in ("E754", "E755", "E756"):
            self.assertEqual(register_row(eid).count("|"), 7, eid)

    def test_this_entry_opens_with_its_first_task(self):
        # ap_first_task_not_first ap_changelog_unindexed ap_index_unlisted ap_owner_decision_unsaid ap_both_panels_unsaid
        # ap_107_answers_missing ap_108_answers_missing
        log = changelog()
        entry = flat("\n".join(log).split("\n- 2.2 (2026-11-28, E754–E756", 1)[1])
        self.assertIn("**İlk iş** (`25` 10b). Teslimden itibaren önyükleme hakeminin hiçbir denetimi kırmızı olmaz",
                      entry[:400])
        for words in ("Kurucu'nun bugünkü işi sürer, sırası `CHANGELOG-14`'ünkidir.",
                      "Sahibin kararı (2026-11-28): hiçbir şey gevşemez; panellerin gevşetme diye adlandırdığı her seçenek "
                      "reddedildi, gevşetmeyeni alındı (E756).",
                      "**L-AM2 daraldı** (sıkılaştırma, sahibe bildirilir; `29u:47-61`, E754)",
                      "Opus ve Sonnet paneli, iki panelin madde satırları birleşik;", "Gevşetme yok; sahip kararı gerekmez;"):
            self.assertIn(words, entry, words)
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("| `tohum/CHANGELOG-25.md` | Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Dördüncü Kayıtları |", index)
        self.assertEqual(log[0], "# Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Dördüncü Kayıtları")
        top = (TOHUM / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(top[10].startswith("- 2.2 (2026-11-28, E754–E756; tohum dönemi AP,"))  # under epochs AU's, AT's, AS's and AR's entries
        self.assertTrue(top[10].endswith("`CHANGELOG-25.md`; başında **İlk iş**."))
        self.assertLessEqual(len(top), 70)  # AF's room
        self.assertLessEqual(len(log), 80)
        self.assertEqual([n for n, line in enumerate(log, 1) if len(line) > 120], [])
        answers = json.loads((BOOT / "reports" / "answers.json").read_text(encoding="utf-8"))["answers"]
        self.assertEqual([(a["id"], a["kind"]) for a in answers if a["changelog"] == "CHANGELOG-25"],
                         [(R107, "answered"), (R108, "answered")])

    def test_every_item_of_seed_107_and_the_declined_loosenings(self):
        # ap_107_items_dropped ap_107_bound_unmarked ap_107_genesis_unmarked ap_107_labels_swapped ap_107_route_loosening
        rows = items(R107)
        self.assertEqual(list(rows), ["evidence_test", "(1) yol", "(1) soru", "(1) not", "(2) kimin kapattığı",
                                      "(3) hangi genesis'ler arası", "(3) soru", "(4) genesis devri", "(4) taban", "liste",
                                      "çatal", GIRIS])
        for name in ("(2) kimin kapattığı", "(3) hangi genesis'ler arası", "(3) soru", "(4) genesis devri", "liste", GIRIS):
            self.assertIn(DECLINED, rows[name], name)
        self.assertIn("\"son genesis'ten beri\" sınırı (gevşetme L-AP1 Opus, L-AP2 Sonnet): " + DECLINED,
                      rows["(3) hangi genesis'ler arası"])
        self.assertIn("kurulduğu gibi kalır (`29u:58-59`; `activate.py:270`)", rows["(4) genesis devri"])
        self.assertIn("Sonnet'in \"gevşetme L-AP1\" adı: okuma E748'de verilmişti, tek yazım onu daraltır, yeni gevşetme "
                      "yok (kayıt)", rows["(1) yol"])
        self.assertIn("L-AM2 daraldı (E754)", rows["(1) yol"])
        self.assertNotIn(DECLINED, rows["(1) yol"])

    def test_every_item_of_seed_108_and_the_declined_loosenings(self):
        # ap_108_items_dropped ap_108_shape_unmarked ap_108_shape_attribution ap_108_c_not_chosen ap_108_b_not_chosen
        # ap_108_b_open_bound_unmarked ap_108_observed_overstated ap_108_e3_dropped
        rows = items(R108)
        self.assertEqual(list(rows), ["evidence_test", "verilen", "boşluk", "gözlenen", "defter", "kusur", "arada (1)",
                                      "arada (2)", "ikiz", "kural kaynağı", "(a)", "(b)", "(c)", "gözlenmedi",
                                      "\"hiçbir şey kırmızı değil\""])
        for name in ("kusur", "arada (2)", "ikiz", "(a)", "(b)"):
            self.assertIn(DECLINED, rows[name], name)
        self.assertIn("(Opus (a'), Sonnet L-AP3); `13:50-58` tutar", rows["arada (2)"])
        self.assertIn("seçildi (`25a:69-72`; Opus ve Sonnet)", rows["(b)"])
        self.assertIn("nokta yoksa hiçbir satır eski değildir; Sonnet'in \"nokta yokken sınır açıktır\"ı: " + DECLINED,
                      rows["(b)"])
        self.assertIn("teyit edildi, canlı döngü `81209a04…`'ü koşar (Opus); kısmen yanıtlandı:", rows["gözlenmedi"])
        self.assertIn("canlı baş biçime uyar (Sonnet, E3; biçim kuralı reddedildi);", rows["defter"])
        self.assertIn("oyuncak için seçildi: P1 aktarımında planlı yeni genesis", rows["(c)"])
        self.assertIn("reddedildi (Opus ve Sonnet): `26f:17-18`'i yeni satırlar için gevşetir", rows["arada (1)"])
        self.assertIn("sonuç `13`'ün zincir kırığıdır, `0d896f0` onu şemayla verir", rows["kusur"])


if __name__ == "__main__":
    unittest.main()
