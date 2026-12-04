"""Fast unit tests for the deterministic rules. Run: python -m pytest -q"""
from catalogqa.checks import credits, identifiers, rights, splits
from catalogqa.identifiers import isrc_problem, normalize_isrc, to_release_upc, upc_problem
from catalogqa.names import initial_match, norm_name, parse_splits

PARTNER = {"id": "T", "name": "Test"}


def row(**kw):
    base = {"row_id": "T-0001", "release_title": "Currents", "release_type": "Album",
            "upc": "602547362193", "release_date": "2015-07-17", "label": "Test", "track_number": "1",
            "track_title": "Let It Happen", "primary_artist": "Tame Impala", "featured_artists": "",
            "isrc": "AUUM71500292", "duration": "7:47", "writers": "Kevin Parker",
            "writer_splits": "Kevin Parker 100%", "producers": "Kevin Parker",
            "master_splits": "Tame Impala 100%", "is_cover": "N"}
    base.update(kw)
    return base


# ---- identifiers
def test_valid_isrc_passes():
    assert isrc_problem("AUUM71500292") is None


def test_isrc_display_format_normalizes():
    assert normalize_isrc("au-um7-15-00292") == "AUUM71500292"
    assert isrc_problem("AU-UM7-15-00292") is None


def test_isrc_letter_o_is_caught():
    assert "designation" in isrc_problem("AUUM7150O292")


def test_isrc_wrong_length_is_caught():
    assert "11 characters" in isrc_problem("AUUM7150029")


def test_upc_check_digit():
    assert upc_problem("602547362193") is None          # real UPC-A
    assert upc_problem("4582214512495") is None         # real EAN-13
    assert "should be 3" in upc_problem("602547362194")


def test_fourteen_digit_barcode_shrinks_safely():
    assert to_release_upc("00602557167108") == "602557167108"


# ---- names and splits
def test_name_normalization():
    assert norm_name("Parker, Kevin") == norm_name("kevin  PARKER")
    assert norm_name("Gaspard Augé") == norm_name("Gaspard Auge")
    assert initial_match("k parker", "kevin parker")


def test_parse_splits():
    shares, bad = parse_splits("Kevin Parker 33.34%; Jay Watson 33.33%; Dom Simper 33.33%")
    assert round(sum(s for _, s in shares), 2) == 100 and not bad


def test_rounding_is_not_an_error():
    r = row(writers="A One; B Two; C Three", writer_splits="A One 33.33%; B Two 33.33%; C Three 33.33%")
    assert not [f for f in splits.run(PARTNER, [r]) if f.code == "writer_splits_total"]


def test_splits_at_95_percent_flagged():
    r = row(writer_splits="Kevin Parker 95%")
    assert any(f.code == "writer_splits_total" for f in splits.run(PARTNER, [r]))


# ---- rights: legit ISRC reuse vs collision
def test_single_and_album_sharing_isrc_is_fine():
    album = row()
    single = row(row_id="T-0002", release_title="Let It Happen", release_type="Single", upc="602547287328")
    flags = rights.run(PARTNER, [album, single])
    assert flags and all(f.severity == "info" for f in flags)


def test_isrc_on_two_different_recordings_is_flagged():
    a = row()
    b = row(row_id="T-0002", release_title="Lonerism", upc="602537065202", track_title="Elephant", duration="3:31")
    assert any(f.code == "isrc_collision" for f in rights.run(PARTNER, [a, b]))


def test_cover_without_writer():
    r = row(is_cover="Y", writers="", writer_splits="")
    assert any(f.code == "cover_without_writer" for f in rights.run(PARTNER, [r]))


# ---- credits
def test_name_variant_found():
    rows = [row(row_id=f"T-{i:04d}") for i in range(1, 6)] + [row(row_id="T-0009", writers="Kevin Parkr",
                                                                 writer_splits="Kevin Parkr 100%")]
    hits = [f for f in credits.run(PARTNER, rows) if f.code == "name_variant"]
    assert [f.row_id for f in hits] == ["T-0009"] and hits[0].route == "human-review"


def test_identifiers_run_clean_on_valid_row():
    assert identifiers.run(PARTNER, [row()]) == []
