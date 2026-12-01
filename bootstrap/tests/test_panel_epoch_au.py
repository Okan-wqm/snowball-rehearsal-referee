"""Seed epoch AU (2026-12-01): the report desk's answer to seed-113 (E761), under the owner's rule that nothing loosens.
`29za:40-43` kept a target's census set "in the referee's own tree", which is `referee/`, and `29e:55-64` refuses any
file there that holds a target's name: the copy's set could not stand under both. The set becomes operator data, per
target, `setup/summary.json` `targets[].census` (`{tool, vector, rules: [{rule_id, units?}]}`), written only by the
operator from the seed's vector group; `referee/` keeps no target's set and `29e` is unchanged (new `tohum/29zd`, with
pointers at `29za:42`, `26c:32`, `26q:74` and `29d:57`; no line moves, no word changes). Two tightenings: the bootstrap
referee reads the key strictly (`config._census`, `census_invalid`) and holds every set equal to its seed group at every
judged pull (`cli.census_check`, `census_set_differs:<index>`, the operator's stop), and every exit request hears
`census_missing:<index>` for a target whose group exists and that has no set (`decide`, never a streak); the toy's seven
move too. Each `census_copy` case of the seed vector gains its `units` beside `purpose`. The operator's objects for the
live summary are derived here exactly as the builder wrote them (`CENSUS_SHA256`). The options a panel proposed and the
operator did not take are marked in CHANGELOG-29 and point at the register. The trailing comment on a test names the
mutants it kills (`local/mutate.py`)."""

import no_real_delays  # noqa: F401  (first: no test waits on a real delay, E751)
import copy
import hashlib
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from snowball_bootstrap import cli, config, decide as decide_mod

from helpers import commit

BOOT = Path(__file__).resolve().parents[1]
ROOT = BOOT.parents[1]
TOHUM = ROOT / "spec" / "tohum"
VECTORS = BOOT / "vectors"
R113 = "seed-113-the-copys-census-set-the-pages-keep-in-the-referees-tree-carries-a-name-genellik-refuses"
NOT_TAKEN = "seçilmedi: operatör kararı (kayıt)"
PAGE = "29zd-vektor-arayuzleri-census-kumesinin-yeri.md"
BASE_SHA = "4f479013a42f4b750e0784cc2500bd17d932af1a"  # the copy's base_sha the census_copy group was derived at (29zc:10)
UNITS = ["platform/libs/outbox", "libs/storage", "web/modules/messaging-module", "web/modules/hr-module"]
# sha256 of the operator's census objects as the builder wrote them (`census-AU.json`, indent 2, one newline):
# the summary the operator writes at delivery carries exactly these
CENSUS_SHA256 = "e76392a860e71939d2466d7359d9f1d153e72da1e8c82e1381cd4b155af0a55f"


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
    return (TOHUM / "CHANGELOG-29.md").read_text(encoding="utf-8").splitlines()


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
    """The report's item rows in CHANGELOG-29, keyed by their label, each row flattened."""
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


def seed_vectors() -> dict:
    return json.loads((VECTORS / "vectors.json").read_text(encoding="utf-8"))


def census_of(group: str) -> dict:
    """A target's census as the operator writes it from the seed group (`29zd` (1), (2)): the vector's order, the rule
    id the last word of each case's command, the units the case carries."""
    rules = []
    for case in seed_vectors()[group]["cases"]:
        row = {"rule_id": case["cmd"].split()[-1]}
        if "units" in case:
            row["units"] = list(case["units"])
        rules.append(row)
    return {"tool": "eslint", "vector": group, "rules": rules}


def operator_objects() -> dict:
    return {"toy": census_of("census"), "copy": census_of("census_copy")}


TOY = {"id": "toy", "repo": "owner/toy", "kind": "toy", "base_sha": None, "identifiers": [], "excluded_paths": [],
       "unit_candidates": ["textkit"]}
COPY = {"id": "copy", "repo": "owner/copy", "kind": "copy", "base_sha": BASE_SHA, "identifiers": ["Zorbalix"],
        "excluded_paths": [], "unit_candidates": list(UNITS)}
BASE = {"seed_commit": "a" * 40, "seed_tree_sha256": "b" * 64}


class Referee:
    """A referee checkout as `census_check` reads it: `setup/summary.json` and, unless told not to, the seed's own
    `vectors/`."""

    def __init__(self, case: unittest.TestCase, vectors: dict | None | bool = True):
        self.root = Path(tempfile.mkdtemp())
        case.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "setup").mkdir()
        if vectors is True:
            shutil.copytree(VECTORS, self.root / "vectors")
        elif isinstance(vectors, dict):
            (self.root / "vectors").mkdir()
            (self.root / "vectors" / "vectors.json").write_text(json.dumps(vectors), encoding="utf-8")

    def summary(self, *targets: dict) -> config.Summary:
        (self.root / "setup" / "summary.json").write_text(json.dumps(dict(BASE, targets=list(targets))),
                                                          encoding="utf-8")
        return config.load_summary(self.root)

    def check(self, *targets: dict) -> list[str]:
        return cli.census_check(self.root, self.summary(*targets))


def with_census(target: dict, census: dict) -> dict:
    return dict(copy.deepcopy(target), census=copy.deepcopy(census))


class PageTest(unittest.TestCase):
    """`29zd` (seed-113): where a running referee finds a target's census set, second reading."""

    def test_the_page_is_a_tohum_page_and_fits(self):  # au_page_long au_stage_line_cited au_index_unlisted
        lines = page("29zd").splitlines()
        self.assertEqual(lines[0], "# Vektör Arayüzleri: Koşan Hakemin `census` Kümesinin Yeri")
        self.assertRegex(lines[2], r"^Tarih: 2026-12-01 · Sürüm: 2\.2 · Durum: taslak · Sahibi: operatör$")
        self.assertEqual(lines[4], "Çapa: `setup/summary.json` (`targets[].census`); "
                                   "`seed/bootstrap/vectors/vectors.json` (`census`, `census_copy`)")
        self.assertLessEqual(len(lines), 80)
        self.assertEqual([n for n, line in enumerate(lines, 1) if len(line) > 120], [])
        # the brain's copies of the stage pages are the Founder's (E180): cited by row or by words, never by line
        self.assertNotRegex(page("29zd"), r"asama-[0-9]/[0-9]+[a-z]?:[0-9]")
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn(f"| `tohum/{PAGE}` | {lines[0].removeprefix('# ')} | {lines[3].removeprefix('Okunma: ')} |", index)
        self.assertTrue((TOHUM / PAGE).is_file())

    def test_no_rule_id_of_the_copys_set_is_on_the_delivered_pages_of_this_epoch(self):
        # the seed's 29zc and vector keep the copy's ids as operator data; the new page and log add none (`29zd:62-64`)
        own = [case["cmd"].split()[-1] for case in seed_vectors()["census_copy"]["cases"]]
        plugins = {rule.split("/")[0] for rule in own if "/" in rule}
        for text in (page("29zd"), "\n".join(changelog()), register_row("E761")):
            for word in plugins | {rule for rule in own if "/" in rule}:
                self.assertNotIn(word, text)

    def test_the_heading_replaces_29za_40_43s_place_and_keeps_29e(self):
        # au_owner_rule_unsaid au_heading_owner au_29e_touched
        text = cited("29zd", 9, 14)
        for words in ("**Koşan hakem bir hedefin `census` kümesini nerede bulur, ikinci okuma** (rapor masası uzlaşısı "
                      "(2026-12-01), seed-113; operatör kararı, sahibin yetkisiyle, sahibin gevşetmeme kuralı altında; "
                      "iki sıkılaştırma, hiçbir şey gevşemez).",
                      "`29za:40-43`'ün kümenin yerini söyleyen sözlerinin (\"kendi ağacında hedefin `kind`'ıyla anahtarlı "
                      "tutar\"; \"Hiçbir dosya okunmadığı için dosya ya da anahtar adı yoktur\") yerine geçer; "
                      "`29za:44-58`, puanlayıcının kuralları (`26q` (10)) ve `29e` durur.",
                      "hakemin ağacı `referee/`'dir (`26c:39`, `25a:15`)"):
            self.assertIn(words, text, words)
        self.assertIn("hakem onu kendi ağacında hedefin `kind`'ıyla anahtarlı tutar", cited("29za", 40))
        self.assertIn("Hiçbir dosya okunmadığı için dosya ya da anahtar adı yoktur", cited("29za", 42, 43))
        self.assertIn("`referee/` altındaki her düzenli dosya", cited("26c", 39))
        self.assertIn("pinli SHA'daki `referee/` ağacı", cited("25a", 15))
        self.assertIn("beyin arşivinin `referee/` altındaki her dosyada koşar", cited("29e", 55, 56))

    def test_1_the_shape(self):  # au_shape_no_vector au_units_partial au_units_any_path au_shape_required
        text = cited("29zd", 15, 20)
        for words in ("Küme operatörün verisidir, hakemin tarafında, hedef başına: `setup/summary.json` "
                      "`targets[].census` = `{tool, vector, rules: [{rule_id, units: [..]}]}`, tam bu anahtarlar; "
                      "`safety_paths` gibi isteğe bağlıdır (`26c:32`).",
                      "`tool` tek araçtır (`29za:24-25`); `vector` kümenin yapıldığı tohum grubudur (oyuncakta `census`, "
                      "kopyada `census_copy`); `rule_id` aracın kendi kimliğidir, vektörün komutunun taşıdığı gibi "
                      "(`29zc:20`);",
                      "`units` kuralın etkin olduğu birimlerdir, her biri hedefin `unit_candidates`'inden (`26c:33`), ya "
                      "her kuralda ya hiçbirinde (oyuncakta yok)."):
            self.assertIn(words, text, words)
        self.assertIn("safety_paths[]?}", cited("26c", 32))
        self.assertIn("Araç `eslint`'tir", cited("29za", 24, 25))
        self.assertIn("`python -m cases.build produce eslint <kural>`", cited("29zc", 20, 21))
        self.assertIn("`unit_candidates` kopyanın aday birim yolları", cited("26c", 33))

    def test_2_and_3_who_writes_and_who_reads(self):
        # au_founder_writes au_any_epoch_changes au_caller_source au_kind_table_kept au_toy_stays au_sources_dropped
        text = cited("29zd", 21, 28)
        for words in ("- (2) **Yazan.** Yalnız operatör, o hedefin tohum vektör grubundan, grubu commit'leyen ya da "
                      "değiştiren tohum dönemini teslim eden adımda; kümeyi yalnız böyle bir dönem değiştirir.",
                      "Kurucu beyin reposuna yazar, hakem reposuna yazmaz (`01a:30`); aktarım `setup/`'ı olduğu gibi tutar "
                      "(`25a:15`). Koşuda hiçbir beyin dosyası, çağıran, politika, `state_root`, vektör dosyası ya da "
                      "hedef kaynak değildir (`29za:41-42` ve `:44-46` durur).",
                      "- (3) **Okuyan.** Döngü ve çıkış hizmet ettikleri hedefin kümesini işin checkout'undaki "
                      "`setup/summary.json`'dan, `targets[]`'ın tek okuyucusuyla okur (`29s` \"Hedefler\"); başka yerden, "
                      "çağırandan asla (`29za:44-46`).",
                      "`referee/` hiçbir hedefin kümesini tutmaz: türe göre tablo yok, oyuncağınki de yok (yedisi de "
                      "taşınır, her tür için tek kural), kural başı birim tablosu yok; `kind` küme seçmez."):
            self.assertIn(words, text, words)
        self.assertIn("Kurucu kimliği beyin reposuna yazar, hakem reposunu okur", cited("01a", 30))
        self.assertIn("`setup/`", cited("25a", 15))
        self.assertIn("koşuda tohumun vektör dosyalarından, politikadan, `state_root`'tan ya da hedeften okumaz",
                      cited("29za", 41, 42))
        self.assertIn("asla çağıranın verdiği bir küme üzerinden değil", cited("29za", 44, 46))
        self.assertIn("`setup/summary.json`'un `targets[]`'ındaki her girdiye", flat(page("29s")))

    def test_4_the_proof_at_every_judged_pull_and_at_every_exit(self):
        # au_check_exit_only au_reason_names_rule au_founder_rejected au_missing_transferable au_missing_streak_page
        # au_sha_dropped au_units_vector_unsaid au_group_kind_unsaid au_s2_bound_by_name au_s2_page_kind_only
        text = cited("29zd", 29, 41)
        for words in ("- (4) **Kanıt.** Bir başı yargılayan her `pull`'da önyükleme hakemi, `vectors_sha256`'yı tuttuğu "
                      "gibi (`01c:62-63`), her `targets[].census`'u `vector`'ünün adlandırdığı gruba eşit tutar.",
                      # review S2 (PR #49, a tightening): a group is bound to the target it was made from, not to a kind
                      "Grup yapıldığı hedefe adla değil, türü ve `base_sha`'sıyla bağlıdır (`census` `base_sha`'sı boş "
                      "oyuncağa, `29za:9-11`, `29o:45-46`; `census_copy` `29zc:10`'un `base_sha`'sındaki kopyaya) ve "
                      "önceki bir hedef onu adlandırmamıştır; aynı araç, kural kimlikleri ve birimleri.",
                      "Fark ya da durduğu hedefe bağlı olmayan grup koşuyu operatörün nedeniyle durdurur: "
                      "`census_set_differs:<hedefin sırası>`; içinde kural kimliği ya da ad yoktur (`29e:62-63`), "
                      "Kurucu'ya ret sayılmaz (`25:65-67`).",
                      "- Her çıkış isteğinde kendine bağlı grubu olan ve `census`'u olmayan hedef kırmızı çıkış nedenidir, "
                      "`census_missing:<sıra>`: çıkış aktarılamaz. Veri operatörün olduğundan Kurucu'nun ret serisine "
                      "sayılmaz.",
                      "`census.rules_total` (`26b:43`; oyuncakta 7, `29za:11`; kopyada 186, `29za:66`) ve raporun yanında "
                      "`census_sha256`, saydığı `census` nesnesinin RFC 8785 baytlarının sha256'sı (`26b`'nin alanları "
                      "durur). Özetin sha256'sı zaten her imzalı sonuçtadır (`25:62-64`).",
                      "- Birimler karşılaştırılabilsin diye tohum vektörünün her `census_copy` vakası `purpose`'un yanında "
                      "yapılı bir `units` anahtarı taşır (operatör verisi; `vectors_sha256` onunla değişir); `census` "
                      "grubu değişmez."):
            self.assertIn(words, text, words)
        self.assertIn("bir başı yargılayan her `pull`'da kendi hash'leriyle karşılaştırır", cited("01c", 62, 63))
        self.assertIn("oyuncak hedefin ESLint yapılandırmasında etkin yedi kural", cited("29za", 9, 11))
        self.assertIn("**`census_copy`**", cited("29zc", 9, 10))
        self.assertIn(f"`base_sha` `{BASE_SHA}`", cited("29zc", 10))
        self.assertIn("oyuncak kurulumda boştur (`null`)", cited("29o", 45, 46))
        self.assertIn("`why` hedefi ve adı yalnız sırasıyla söyler", cited("29e", 62, 63))
        self.assertIn("Kurucu'ya ret sayılmaz", cited("25", 65, 67))
        self.assertIn("`census` `{rules_total, rules_covered, misses}`", cited("26b", 43))
        self.assertIn("Birleşim 186 kuraldır", cited("29za", 66))
        self.assertIn("`operator_hashes`", cited("25", 62, 64))

    def test_5_missing_malformed_altered(self):  # au_missing_counts au_invalid_counted au_drop_red_lost au_altered_unsaid
        text = cited("29zd", 42, 48)
        for words in ("- (5) **Eksik, bozuk, değişmiş.** Döngüde `census`'u olmayan hedefin sayımı yoktur, hükmü asla "
                      "`PASS` değildir (`29za:47-49`).",
                      "(1) olmayan, iki araçlı, kuralsız, bir kuralı iki kez ya da `units`'i yalnız bazı kurallarda "
                      "taşıyan küme `census_invalid`'dir: sayılmaz, hükmü asla `PASS` değildir (`29za:50-52`); önyükleme "
                      "hakemi onu okurken koşuyu durdurur (operatör dosyası, `26c`).",
                      "Okunamayan özet `summary_unreadable`'dır (beyin `33e4607`, `referee/loop/cek.py:156-157`, "
                      "`:171-172`).",
                      "Yargılanan bir `pull`'dan sonra değişen küme bir sonrakinde (4) ile yakalanır; Kurucu onu (2) "
                      "gereği değiştiremez. `29za:13` gücünü korur: düşen kural kimin düşürdüğüne bakmadan kırmızıdır."):
            self.assertIn(words, text, words)
        self.assertIn("hükmü asla `PASS` değildir", cited("29za", 47, 49))
        self.assertIn("(`census_invalid`), sayılmaz, hükmü asla `PASS` değildir", cited("29za", 50, 52))
        self.assertIn("vektördeki bir kuralı düşüren katalog daha küçük bir payda değil, kırmızı bir nedendir",
                      cited("29za", 12, 13))

    def test_6_generality_unchanged(self):  # au_genellik_narrowed au_exception_allowed
        self.assertEqual(cited("29zd", 49, 50),
                         "- (6) **Genellik değişmez.** `29e:55-64` yazıldığı gibi `referee/` altındaki her dosyada okunur, "
                         "testler ve tutulan mutantlar dahil; bir ad, dosya, sözcük ya da kodlama için istisna yoktur; "
                         "tanımlayıcı listesi değişmez.")
        self.assertIn("ad alt dizge olarak aranır", cited("29e", 59))

    def test_declined_wider_and_not_covered(self):
        # au_declined_digest_taken au_c_not_owner au_iv_taken au_file_taken au_wider_kind_keyed au_one_group_shared
        # au_not_covered_dropped
        text = cited("29zd", 52, 57)
        for words in ("**Reddedilenler.** Kural kimliklerinin özeti, bölünmüş ya da kodlanmış kimlik (raporun (i)'si ve "
                      "(b) okunuşu): denetimden saklanmaktır,",
                      "Yedi kuralı düşürmek ((ii)): `29za:13` onu kırmızı sayar.",
                      "Bir sözcüğün ya da veri dosyasının muafiyeti ((c)): #genellik'in gevşetilmesidir, yalnız "
                      "sahibindir, sayfalar onu gerektirmez.",
                      "Dönemden önce yeni bir çıkış isteği ((iv)).",
                      "`setup/` altında sha256'sıyla adlandırılmış ayrı bir dosya ((a)'nın ikinci biçimi): ikinci bir yer, "
                      "kazanç yok.",
                      "Raporun (iii)'sü (1)-(3) ile cevaplanır: tek yer, yasak yerlerden biri değil."):
            self.assertIn(words, text, words)
        self.assertEqual(cited("29zd", 59, 60),
                         "**Addan geniş.** Küme hedef başınadır: herhangi bir türden ikinci hedefin kendi `census`'u ve "
                         "kendi vektör grubu olur; onlar olmadan sayımı yoktur, hükmü asla `PASS` değildir. Bir grup tek "
                         "bir hedefin kümesidir.")
        self.assertEqual(cited("29zd", 62, 64),
                         "**Kapsamadığı.** Kütüphanenin bir kural için hangi operatörleri tuttuğu (`29za:12-13`, "
                         "`:24-25`); iki aracın rapor biçimi (ertelendi, `29za:50-53`); tohumun vektörü kopyanın kural "
                         "kimliklerini operatör verisi olarak tutar (`29zc`); Kurucu'nun push öncesi ad denetimi "
                         "Kurucu'nundur.")
        self.assertIn("İki aracın rapor biçimi ikinci bir aracın ilk `census` vektörüne ertelendi", cited("29za", 52, 53))

    def test_adopted_as_built_cites_the_build(self):  # au_built_line_wrong au_built_commit_wrong au_built_use_dropped
        # the desk's rule of 2026-11-30: each "adopted as built" clause cites the brain file:line that builds it, opened
        # at the named commit (the seed CI cannot read the brain: the lines are pinned here as the builder read them)
        text = cited("29zd", 66, 71)
        for words in ("**Kurulduğu gibi benimsenen** (beyin `33e4607`; her satır açılıp okundu).",
                      "`report(..., census, enabled_in)` (`referee/harness/score.py:387-389`)",
                      "tek araç değil, kural yok, bir kural iki kez, birimler kümeye uymuyor (`:276-301`); küme "
                      "verilmezse hüküm `PASS` değil `census_vector_absent`'tır (`:434-435`).",
                      "Kümenin bugünkü tek canlı kullanımı `referee/loop/cek.py:353`'tür (önerinin `rules`'u); kaynağı "
                      "hizmet edilen hedefin alanı olur, türün tablosu değil.",
                      "Puanlayıcının çağırandan aldığı `--census` yalnız iki dosyalı vektör komutunundur (`29za:44-46`)."):
            self.assertIn(words, text, words)
        self.assertNotIn("score.py:52-53", flat(page("29zd")))  # the docstring states the interface, `:387-389` builds it

    def test_seed_and_operator_data_in_order(self):  # au_order_reversed au_same_window_dropped au_live_tolerance_unsaid
        self.assertEqual(cited("29zd", 73, 77),
                         "**Tohum ve operatör verisi.** Önyükleme hakemi `targets[].census`'u kabul eder ve biçimini (5) "
                         "denetler; kabul etmeseydi anahtarı yazmak her koşuyu durdururdu. (4)'ün iki denetimi onundur. "
                         "Sıra: önce tohum dönemi teslim edilir; operatör iki hedefin `census`'unu (oyuncak 7 kural, kopya "
                         "186 kural birimleriyle, vektörden) hakem reposunun `setup/summary.json`'una aynı STOP "
                         "penceresinde, STOP kalkmadan yazar; arada başı yargılayan hiçbir `pull` koşmaz. Canlı döngünün "
                         "aktarılmış Aşama 0 ağacı `targets[]` girdisini adlandırdığı anahtarlarla okur, yeni anahtarı "
                         "reddetmez.")
        self.assertEqual(len(page("29zd").splitlines()), 77)


class PointersTest(unittest.TestCase):
    """In-line pointers, no line added or moved and no word changed (precedent `26h:44`, `26j:28`)."""

    def test_the_required_pointer_ends_29za_40s_first_sentence(self):  # au_pointer_29za_missing au_29za_line_moved
        lines = page("29za").splitlines()
        self.assertEqual(len(lines), 69)
        self.assertEqual(lines[41], "  hedeften okumaz (`29za:9` \"hakemin tarafında sabittir\", `29za:28-29`, `26q:74-80`). "
                                    "Yerine geçen: `29zd` (seed-113). Hiçbir dosya okunmadığı için")
        self.assertTrue(lines[39].startswith("- (1) Küme hakemin kendisinindir: hakem onu kendi ağacında"))
        self.assertTrue(lines[58].startswith("**Kopyanın `census` vektörü var**"))
        self.assertEqual(flat(page("29za")).count("`29zd`"), 1)

    def test_the_other_pointers_and_where_none_went(self):
        # au_pointer_26c_missing au_pointer_26q_missing au_pointer_29d_missing au_pointer_27_added
        c = page("26c").splitlines()
        self.assertEqual(len(c), 80)
        self.assertTrue(c[31].startswith("safety_paths[]?}` (`identifiers` genellik denetiminin ad listesidir"))
        self.assertTrue(c[31].endswith("`excluded_paths` operatör verisidir, hakem kodu değildir; isteğe bağlı `census` "
                                       "hedefin sayım kümesidir, biçimi ve yeri `29zd`;"))
        q = page("26q").splitlines()
        self.assertEqual(len(q), 80)
        self.assertEqual(q[73], "- (10) Payda: `rules_total` hedefin `census` vektörünün kural kümesidir (`29za:9-22`; "
                                "koşuda okunan küme `targets[].census`'tur, `29zd`; oyuncakta `eslint`'in yedi")
        d = page("29d").splitlines()
        self.assertEqual(len(d), 57)
        self.assertEqual(d[56], "`census`'unki gibi çıkış partisidir. Vakalarının `units`'i ve kümenin koşudaki yeri "
                                "`29zd`'dedir (seed-113).")
        # 27:55 states neither where the set lives nor the row's shape: no pointer there
        self.assertNotIn("29zd", page("27"))
        self.assertTrue(page("27").splitlines()[54].startswith("| `setup/summary.json`, hakem reposu | operatör |"))


class CensusFormTest(unittest.TestCase):
    """`config._census` (`29zd` (1), (5)): the bootstrap referee reads `targets[].census` strictly; anything else is
    `census_invalid` and stops the run (an operator file)."""

    def load(self, row: dict) -> config.Target:
        return config.target(json.loads(json.dumps(row)), "setup/summary.json targets[1]")

    def test_the_key_is_optional_and_read(self):  # au_census_key_refused au_census_dropped_from_target
        self.assertIsNone(self.load(COPY).census)
        found = self.load(with_census(COPY, census_of("census_copy"))).census
        self.assertEqual((found.tool, found.vector, len(found.rules)), ("eslint", "census_copy", 186))
        self.assertTrue(all(r.units for r in found.rules))
        toy = self.load(with_census(TOY, census_of("census"))).census
        self.assertEqual([r.units for r in toy.rules], [None] * 7)
        self.assertEqual(config.TARGET_OPTIONAL_KEYS, frozenset({"safety_paths", "census"}))

    def test_every_malformed_set_is_census_invalid(self):
        # au_census_extra_key au_tool_unchecked au_vector_unchecked au_rules_empty_ok au_rule_extra_key au_rule_id_empty
        # au_units_outside_candidates au_units_duplicate_ok au_units_empty_ok au_rule_twice_ok au_units_some_ok
        good = census_of("census_copy")
        first = good["rules"][0]["units"][0]

        def edit(fn):
            census = copy.deepcopy(good)
            fn(census)
            return census

        bad = {
            "not an object": [good["rules"]],
            "an extra key": dict(good, note="x"),
            "no vector": {k: v for k, v in good.items() if k != "vector"},
            "an empty tool": dict(good, tool=" "),
            "a tool that is no string": dict(good, tool=["eslint", "tsc"]),
            "an empty vector": dict(good, vector=""),
            "no rule": dict(good, rules=[]),
            "rules not a list": dict(good, rules={"r": 1}),
            "a rule of another tool": edit(lambda c: c["rules"][3].update(tool="tsc")),
            "a rule with an empty id": edit(lambda c: c["rules"][3].update(rule_id="")),
            "a rule id that is no string": edit(lambda c: c["rules"][3].update(rule_id=7)),
            "a rule twice": edit(lambda c: c["rules"].append(copy.deepcopy(c["rules"][0]))),
            "units on some rules only": edit(lambda c: c["rules"][5].pop("units")),
            "a unit outside unit_candidates": edit(lambda c: c["rules"][2].update(units=["src/other"])),
            "a unit twice": edit(lambda c: c["rules"][2].update(units=[first, first])),
            "no unit": edit(lambda c: c["rules"][2].update(units=[])),
            "units not a list": edit(lambda c: c["rules"][2].update(units=first)),
        }
        for why, census in bad.items():
            with self.subTest(why=why):
                with self.assertRaises(config.ConfigError) as caught:
                    self.load(dict(COPY, census=census))
                message = str(caught.exception)
                self.assertTrue(message.startswith("census_invalid: setup/summary.json targets[1].census"), message)
                for rule in good["rules"]:  # a rule is named by its index, never by its id (`29e`)
                    self.assertNotIn(rule["rule_id"], message)
        with self.assertRaises(config.ConfigError) as caught:  # an empty set is refused as one, not by a later rule
            self.load(dict(COPY, census=dict(good, rules=[])))
        self.assertIn("rules must be a non-empty list", str(caught.exception))
        with self.assertRaises(config.ConfigError):  # units against the target's own candidates: the toy has none
            self.load(dict(TOY, census=dict(census_of("census"), rules=[{"rule_id": "yoda", "units": ["src"]}])))


class CensusCheckTest(unittest.TestCase):
    """`cli.census_check` (`29zd` (4)): at every judged pull each set equals the seed group its `vector` names; what an
    exit request hears of a target with no set."""

    def setUp(self):
        self.referee = Referee(self)
        self.toy = with_census(TOY, census_of("census"))
        self.copy = with_census(COPY, census_of("census_copy"))

    def assert_differs(self, index: int, *targets: dict) -> None:
        with self.assertRaises(config.ConfigError) as caught:
            self.referee.check(*targets)
        message = str(caught.exception)
        self.assertTrue(message.startswith(f"census_set_differs:{index}: "), message)
        self.assertIn("never the Founder's rejection", message)
        for case in seed_vectors()["census_copy"]["cases"] + seed_vectors()["census"]["cases"]:
            self.assertNotIn(case["cmd"].split()[-1], message)

    def test_the_operators_objects_are_the_seed_groups(self):  # au_vector_units_wrong au_vector_units_dropped
        # the objects the operator writes into the live summary, byte for byte as the builder produced them
        objects = operator_objects()
        self.assertEqual(hashlib.sha256((json.dumps(objects, indent=2, ensure_ascii=False) + "\n").encode()).hexdigest(),
                         CENSUS_SHA256)
        self.assertEqual((len(objects["toy"]["rules"]), len(objects["copy"]["rules"])), (7, 186))
        self.assertEqual(self.referee.check(self.toy, self.copy), [])

    def test_a_dropped_rule_stops_the_run(self):  # au_rules_not_compared
        for index, target in ((0, self.toy), (1, self.copy)):
            with self.subTest(target=target["id"]):
                dropped = copy.deepcopy(target)
                dropped["census"]["rules"].pop(index * 17)
                pair = [self.toy, self.copy]
                pair[index] = dropped
                self.assert_differs(index, *pair)
        extra = copy.deepcopy(self.toy)
        extra["census"]["rules"].append({"rule_id": "eqeqeq"})
        self.assert_differs(0, extra, self.copy)

    def test_other_units_or_another_tool_stop_the_run(self):  # au_units_not_compared au_tool_not_compared
        narrowed = copy.deepcopy(self.copy)
        wide = next(r for r in narrowed["census"]["rules"] if len(r["units"]) > 1)
        wide["units"].pop()
        self.assert_differs(1, self.toy, narrowed)
        widened = copy.deepcopy(self.copy)
        thin = next(r for r in widened["census"]["rules"] if len(r["units"]) == 1)
        thin["units"] = list(UNITS)  # a widened unit set makes a rule easier to place
        self.assert_differs(1, self.toy, widened)
        self.assert_differs(0, dict(self.toy, census=dict(self.toy["census"], tool="tsc")), self.copy)

    def test_a_set_with_no_group_of_its_target_stops_the_run(self):
        # au_group_kind_unchecked au_group_named_twice_ok
        swapped = dict(TOY, census=dict(census_of("census_copy")), unit_candidates=list(UNITS))
        self.assert_differs(0, swapped, self.copy)  # the copy's group on the toy
        self.assert_differs(0, dict(TOY, census=dict(self.toy["census"], vector="census_toy")), self.copy)
        second = with_census(dict(COPY, id="copy2", repo="owner/copy2"), census_of("census_copy"))
        self.assert_differs(2, self.toy, self.copy, second)  # one group is one target's set

    def test_s2_a_group_is_bound_to_its_own_target(self):  # au_s2_binding_kind_only au_s2_missing_kind_only
        # au_s2_binding_table
        # review S2 (PR #49, a tightening): the group is bound to the target it was made from by kind and base_sha
        other = dict(COPY, id="copy2", repo="owner/copy2", base_sha="c" * 40)
        misbound = with_census(other, census_of("census_copy"))
        self.assert_differs(2, self.toy, COPY, misbound)  # the copy's group on a second copy target
        self.assert_differs(1, self.toy, misbound, COPY)  # whatever the order
        self.assert_differs(1, self.toy, with_census(dict(COPY, base_sha="c" * 40), census_of("census_copy")))
        self.assert_differs(0, with_census(dict(TOY, base_sha="d" * 40), census_of("census")), self.copy)
        # at the exit the target the group is bound to owes its set, however another target holds it
        self.assertEqual(self.referee.check(self.toy, COPY, other), ["census_missing:1"])
        self.assertEqual(self.referee.check(self.toy, other, COPY), ["census_missing:2"])
        self.assertEqual(self.referee.check(self.toy, self.copy, other), [])  # its own group comes with its epoch
        self.assertEqual(self.referee.check(dict(TOY, base_sha="d" * 40), self.copy), [])
        self.assertEqual(cli.CENSUS_GROUPS, {"census": ("toy", None), "census_copy": ("copy", BASE_SHA)})
        group = seed_vectors()["census_copy"]
        self.assertIn(f" at {BASE_SHA}", group["source"])
        record = json.loads((BOOT / "local" / "census_copy.json").read_text(encoding="utf-8"))
        self.assertEqual(record["base_sha"], BASE_SHA)
        bare = Referee(self, vectors=None)
        with self.assertRaises(config.ConfigError) as caught:
            bare.check(self.toy)
        self.assertTrue(str(caught.exception).startswith("census_set_differs:0: "))

    def test_what_an_exit_hears_of_a_target_without_a_set(self):  # au_missing_dropped au_missing_without_group
        self.assertEqual(self.referee.check(TOY, COPY), ["census_missing:0", "census_missing:1"])
        self.assertEqual(self.referee.check(self.toy, COPY), ["census_missing:1"])
        self.assertEqual(self.referee.check(TOY, self.copy), ["census_missing:0"])
        second = dict(COPY, id="copy2", repo="owner/copy2", base_sha="c" * 40)
        self.assertEqual(self.referee.check(self.toy, self.copy, second), [])  # its own group comes with its epoch
        self.assertEqual(Referee(self, vectors=None).check(TOY, COPY), [])  # no group, nothing to miss
        self.assertEqual(Referee(self, vectors={"census": seed_vectors()["census"]}).check(TOY, COPY),
                         ["census_missing:0"])
        self.assertEqual(self.referee.check(), [])

    def test_a_broken_seed_group_stops_the_run(self):
        # au_group_case_unchecked au_group_units_some_ok au_group_two_tools_ok au_vectors_unreadable_ok
        group = copy.deepcopy(seed_vectors()["census_copy"])
        broken = {
            "a case of another command": lambda g: g["cases"][4].update(cmd="python -m cases.build list eslint x"),
            "a rule twice": lambda g: g["cases"].append(copy.deepcopy(g["cases"][0])),
            "units on some cases only": lambda g: g["cases"][4].pop("units"),
            "empty units": lambda g: g["cases"][4].update(units=[]),
            "two tools": lambda g: g["cases"][4].update(cmd="python -m cases.build produce tsc strict"),
            "no case": lambda g: g.update(cases=[]),
        }
        for why, fn in broken.items():
            with self.subTest(why=why):
                g = copy.deepcopy(group)
                fn(g)
                referee = Referee(self, vectors={"census_copy": g})
                with self.assertRaises(config.ConfigError) as caught:
                    referee.check(COPY)
                self.assertIn("vectors/vectors.json census_copy", str(caught.exception))
        referee = Referee(self, vectors=None)
        (referee.root / "vectors").mkdir()
        (referee.root / "vectors" / "vectors.json").write_text("{not json", encoding="utf-8")
        with self.assertRaises(config.ConfigError):
            referee.check(COPY)

    def test_the_seed_vector_carries_each_copy_rules_units(self):  # au_vector_units_wrong au_vector_units_dropped
        record = json.loads((BOOT / "local" / "census_copy.json").read_text(encoding="utf-8"))["union"]
        cases = seed_vectors()["census_copy"]["cases"]
        self.assertEqual(len(cases), 186)
        for case in cases:
            rule = case["cmd"].split()[-1]
            with self.subTest(rule=rule):
                self.assertEqual(list(case), ["id", "purpose", "units", "cmd", "fixture", "expect", "changed"])
                self.assertEqual(case["units"], record[rule])
                self.assertTrue(case["purpose"].endswith("enabled in: " + ", ".join(case["units"]) + "."))
        self.assertFalse(any("units" in case for case in seed_vectors()["census"]["cases"]))
        self.assertEqual(set(cli.CENSUS_GROUPS), {"census", "census_copy"})


class PullAndExitTest(unittest.TestCase):
    """Through `pull` and `decide`: the check stops the run before any head is judged; the exit hears
    `census_missing:<index>`, which keeps it closed and never counts against the Founder."""

    def setUp(self):
        from test_flow import Flow
        self.flow = Flow("test_full_stage0_path")
        self.flow.setUp()
        self.addCleanup(self.flow.tearDown)

    def summary(self, census: dict | None) -> None:
        path = self.flow.referee / "setup" / "summary.json"
        doc = json.loads(path.read_text())
        doc["targets"] = [dict(doc["targets"][0], unit_candidates=list(UNITS), base_sha=BASE_SHA)]
        if census is None:
            doc["targets"][0].pop("census", None)
        else:
            doc["targets"][0]["census"] = census
        path.write_text(json.dumps(doc))

    def test_the_exit_hears_a_missing_set_and_nothing_else_changes(self):
        # au_exit_meta_dropped au_pull_not_passed au_decide_missing_ignored au_census_missing_streak au_check_not_called
        flow = self.flow
        exit_sha = flow.accepted_stage0()
        (flow.referee / "vectors").mkdir()
        (flow.referee / "vectors" / "vectors.json").write_text(
            json.dumps({"census_copy": seed_vectors()["census_copy"]}), encoding="utf-8")
        self.summary(None)
        commit(flow.brain, {"referee/ledger/more.py": "y = 1\n"}, "a code push")
        meta = flow.pull()
        self.assertEqual(meta["kind"], "code")
        self.assertNotIn("census_missing", meta)  # a code push hears nothing of it
        flow.state["last_accepted_sha"] = exit_sha
        frozen = flow.state["frozen_specs"]["spec/asama-0"]
        commit(flow.brain, {"referee/ledger/more.py": None,
                            "exit-request.json": json.dumps({"stage": 0, "sha": exit_sha, "spec_sha256": frozen})},
               "exit request")
        flow.state["last_evaluated_sha"] = None
        saved = json.loads(json.dumps(flow.state))
        meta = flow.pull()
        self.assertEqual((meta["kind"], meta["census_missing"]), ("exit", ["census_missing:0"]))
        with mock.patch("snowball_bootstrap.decide.EXIT_NOT_CHECKED", {}):
            result = flow.finish(meta, run=flow.green_run(meta), jobs={"getir": "success", "kos": "success"})
        self.assertEqual((result["verdict"], result["exit"]["transferable"]), ("rejected", False))
        [reason] = result["reasons"]
        self.assertEqual((reason["kind"], reason["ref"]), ("exit_condition", "census_missing:0"))
        self.assertEqual(reason["detail"], decide_mod.CENSUS_MISSING_DETAIL)
        self.assertFalse(decide_mod.counts_against_founder(reason))
        self.assertEqual(result["state"]["reject_streaks"], {})
        self.assertTrue(decide_mod.counts_against_founder({"kind": "exit_condition", "ref": "referee_tree_hash"}))
        # the operator writes the set: the same request is transferable
        flow.state = json.loads(json.dumps(saved))
        self.summary(census_of("census_copy"))
        meta = flow.pull()
        self.assertNotIn("census_missing", meta)
        with mock.patch("snowball_bootstrap.decide.EXIT_NOT_CHECKED", {}):
            result = flow.finish(meta, run=flow.green_run(meta), jobs={"getir": "success", "kos": "success"})
        self.assertEqual((result["verdict"], result["exit"]["transferable"]), ("accepted", True), result["reasons"])

    def test_a_set_that_differs_stops_the_pull_before_any_head(self):  # au_check_not_called au_rules_not_compared
        flow = self.flow
        (flow.referee / "vectors").mkdir()
        (flow.referee / "vectors" / "vectors.json").write_text(
            json.dumps({"census_copy": seed_vectors()["census_copy"]}), encoding="utf-8")
        flow.accepted_stage0()
        census = census_of("census_copy")
        census["rules"].pop(0)
        self.summary(census)
        commit(flow.brain, {"referee/ledger/more.py": "y = 1\n"}, "a code push")
        out = Path(flow.tmp.name) / "stopped"
        state = Path(flow.tmp.name) / "state-stopped.json"
        state.write_text(json.dumps(flow.state))
        with mock.patch("sys.stderr") as err:
            rc = cli.main(["pull", "--root", str(flow.referee), "--state", str(state), "--work",
                           str(Path(flow.tmp.name) / "work"), "--out", str(out), "--remote", str(flow.brain)])
        self.assertEqual(rc, 2)
        printed = "".join(call.args[0] for call in err.write.call_args_list)
        self.assertIn("stop: census_set_differs:0: ", printed)
        self.assertFalse((out / "meta.json").exists())  # no head was judged

    def test_the_check_sits_beside_the_vectors_hash(self):  # au_check_not_called
        code = (BOOT / "snowball_bootstrap" / "cli.py").read_text(encoding="utf-8")
        self.assertIn("    hashes = operator_hashes(root, summary_cfg)  # a vectors or seats hash the summary does not "
                      "name stops the run (`25`)\n    census_missing = census_check(root, summary_cfg)", code)


class RecordsTest(unittest.TestCase):
    def test_the_register_row(self):  # au_e761_open au_e761_tightening_unsaid au_e761_opus_unmarked au_e761_docstring
        # au_e761_s2_dropped
        # au_e761_live_unsaid
        row = register_row("E761")
        for words in ("seed-113 (Kurucu raporu)", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "sahibin yetkisiyle, sahibin gevşetmeme kuralı altında", "yeni `29zd`",
                      "**Sıkılaştırma** (sahibe bildirilir): önyükleme hakemi bir başı yargılayan her `pull`'da",
                      "`census_set_differs:<sıra>`", "`census_missing:<sıra>`", "**Sıkılaştırma**: oyuncağın yedisi de "
                      "taşınır.", "uzlaşının `score.py:52-53`'ü belge dizgisidir, yapım `:387-389`'dadır",
                      "Opus'un `vector`'süz biçimi, yalnız çıkışta `census_mismatch:<id>`'si, \"vektör değişmez\"i ve "
                      "`29za:70-80` yeri benimsenmedi", f"\"{NOT_TAKEN}\" buraya işaret eder",
                      "canlı döngünün aktarılmış Aşama 0 ağacı yeni anahtarı reddetmez (okundu)",
                      "Gevşetme yok, sahip kararı gerekmez.",
                      "PR #49 incelemesi (sıkılaştırma, hiçbir şey gevşemez): S2, grup türe değil yapıldığı hedefe "
                      "bağlıdır, adla değil, türü ve `base_sha`'sıyla"):
            self.assertIn(words, row, words)
        self.assertTrue(row.endswith("| seed-113; E744; E743 | kapandı (tohum dönemi AU; küme hedef başına operatör "
                                     "verisidir, önyükleme hakemi onu vektöre tutar, sahibe bildirilir) |"))
        self.assertEqual(row.count("|"), 7)

    def test_this_entry_opens_with_its_first_task(self):
        # au_first_task_not_first au_changelog_unindexed au_index_cl_unlisted au_both_panels_unsaid au_answers_missing
        log = changelog()
        entry = flat("\n".join(log).split("\n- 2.2 (2026-12-01, E761", 1)[1])
        self.assertIn("**İlk iş** (`25` 10b). Teslimden sonra operatör iki hedefin `targets[].census`'unu aynı STOP "
                      "penceresinde yazar (`29zd:73-77`)", entry[:400])
        for words in ("Sahibin kuralı: hiçbir şey gevşemez.", "Opus ve Sonnet paneli, iki panelin madde satırları birleşik",
                      "İki sıkılaştırma (sahibe bildirilir)", "`29e` değişmez (yeni `29zd`)",
                      "`29e`, tanımlayıcı listesi ve `29za:13` değişmedi; istisna eklenmedi."):
            self.assertIn(words, entry, words)
        index = (ROOT / "spec" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("| `tohum/CHANGELOG-29.md` | Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Sekizinci Kayıtları |", index)
        self.assertEqual(log[0], "# Değişiklik Günlüğü — Tohum, 2.2'nin Yirmi Sekizinci Kayıtları")
        top = (TOHUM / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(top[6].startswith("- 2.2 (2026-12-01, E761; tohum dönemi AU,"))  # the newest entry
        self.assertTrue(top[6].endswith("`CHANGELOG-29.md`; başında **İlk iş**."))
        self.assertLessEqual(len(top), 70)  # AF's room
        self.assertLessEqual(len(log), 80)
        self.assertEqual(len((TOHUM / "CHANGELOG-28.md").read_text(encoding="utf-8").splitlines()), 80)  # it was full
        self.assertEqual([n for n, line in enumerate(log, 1) if len(line) > 120], [])
        answers = json.loads((BOOT / "reports" / "answers.json").read_text(encoding="utf-8"))["answers"]
        self.assertEqual([(a["id"], a["kind"]) for a in answers if a["changelog"] == "CHANGELOG-29"],
                         [(R113, "answered")])

    def test_every_item_of_seed_113_and_the_options_not_taken(self):
        # au_113_items_dropped au_113_opus_vector_unmarked au_113_opus_mismatch_unmarked au_113_opus_vector_change_unmarked
        # au_113_opus_place_unmarked au_113_chosen_marked au_113_pointers_unsaid au_s2_cl_row_dropped au_113_which_name_both
        # au_113_preamble_carried
        rows = items(R113)
        self.assertEqual(list(rows), ["ref", "evidence_test, komut 1-2", "evidence_test, komut 3-4",
                                      "evidence_test, komut 5-8", "gözlenen", "hangi ad", "nerede durur, tablo",
                                      "nerede durur, mutant", "neden `referee/`'de", "genellik okuması", "iki kural",
                                      "yapılmayan, özet", "yapılmayan, düşürmek", "yapılmayan, dış dosya",
                                      "yapılmayan, çıkış isteği", "kendi eksiği", "addan geniş", "sorulan",
                                      "okunuş (a), biçim", "okunuş (a), sha256'lı dosya", "okunuş (a), yazan",
                                      "okunuş (a), okuyan", "okunuş (a), oyuncağın yedisi", "okunuş (a), payda",
                                      "okunuş (a), taslak", "okunuş (b)", "okunuş (c)", "cevaba dek, çıkış isteği",
                                      "cevaba dek, kod push'ları", "cevaba dek, vektör", "inceleme S2"])
        self.assertIn("sıkılaştırma (`29zd:29-36`): grup yapıldığı hedefe adla değil, türü ve `base_sha`'sıyla "
                      "bağlıdır; başka bir hedefte duran grup `census_set_differs:<sıra>` ile durdurur, kendine bağlı "
                      "grubu olup `census`'u olmayan hedef çıkışta `census_missing:<sıra>`'dır; hiçbir şey gevşemez.",
                      rows["inceleme S2"])
        # only Part A rows: who said "neither confirmed nor denied", and no panel's preamble
        self.assertIn("ne teyit ne ret (Sonnet);", rows["hangi ad"])
        self.assertNotIn("Python", rows["evidence_test, komut 1-2"])
        marked = {"ref": "Opus'un `29za:70-80`'i: " + NOT_TAKEN,
                  "okunuş (a), biçim": "Opus'un `vector`'süz biçimi: " + NOT_TAKEN,
                  "okunuş (a), taslak": "Opus'un yalnız çıkışta `census_mismatch:<id>`'si: " + NOT_TAKEN,
                  "cevaba dek, vektör": "Opus'un \"vektör değişmez\"i: " + NOT_TAKEN}
        for name, words in marked.items():
            self.assertIn(words, rows[name], name)
        for name in set(rows) - set(marked):
            self.assertNotIn(NOT_TAKEN, rows[name], name)
        self.assertIn("her yargılayan `pull`'da `census_set_differs:<sıra>` (Sonnet), her çıkışta `census_missing:<sıra>` "
                      "(Opus), raporda `census.rules_total` (Sonnet) ve `census_sha256` (Opus)", rows["okunuş (a), taslak"])
        self.assertIn("raporun sözüne dayanıldı, hüküm dosyası okunmadı (Opus ve Sonnet)", rows["gözlenen"])
        self.assertIn("taşınır (`29zd:27`; Opus ve Sonnet)", rows["okunuş (a), oyuncağın yedisi"])
        self.assertIn("reddedildi: ikinci yer, kazanç yok", rows["okunuş (a), sha256'lı dosya"])
        self.assertIn("reddedildi: #genellik'in gevşetilmesi, yalnız sahibin", rows["okunuş (c)"])
        tail = flat("\n".join(changelog()).split("    `units` alır", 1)[1])
        self.assertIn("İşaretler (sözler durur, satır kaymaz): `29za:42` (ilk cümlenin sonu), `26c:32` (satırın biçimi), "
                      "`26q:74` (payda), `29d:57` (grubun `units`'i); `27:55` kümenin yerini ya da satırın biçimini "
                      "söylemez, işaret almadı.", tail)
        # every 29zd line a row cites holds what the row says
        self.assertIn("**Koşan hakem", cited("29zd", 9))
        self.assertIn("**Reddedilenler.**", cited("29zd", 52))
        self.assertIn("**Addan geniş.**", cited("29zd", 59))
        self.assertIn("**Kurulduğu gibi benimsenen**", cited("29zd", 66))
        self.assertIn("**Tohum ve operatör verisi.**", cited("29zd", 73))
        self.assertNotRegex("\n".join(changelog()), r"asama-[0-9]/[0-9]+[a-z]?:[0-9]")


if __name__ == "__main__":
    unittest.main()
