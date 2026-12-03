from __future__ import annotations

import pytest

from jobradar.config import FEED_SETTINGS, SOURCES, find_config_path, parse_config
from jobradar.skills import KNOWN_SKILLS
from jobradar.sources import build_sources

MINIMAL = {"searches": {"jobs": {"title_include": ["devops"]}}}


def test_repository_config_is_valid(app_config):
    assert app_config.boards, "at least one board should be configured"
    assert all(board.source in SOURCES for board in app_config.boards)
    assert [search.name for search in app_config.searches] == ["devops", "product"]
    assert all(search.filters.title_include for search in app_config.searches)
    assert app_config.max_per_run >= 1
    assert set(app_config.feeds) <= set(FEED_SETTINGS)


def test_repository_skills_use_known_names(app_config):
    # A typo would silently never match, so the repository config sticks to the known list.
    assert app_config.search("devops").filters.skills.have
    for search in app_config.searches:
        assert search.filters.skills.have <= set(KNOWN_SKILLS)


def test_searches_share_the_filters_and_keep_their_own_titles():
    config = parse_config(
        {
            "filters": {"locations": ["berlin"], "skip_german_ads": True},
            "searches": {
                "devops": {"title": "DevOps", "title_include": ["devops"], "skills": ["aws", "X"]},
                "product": {"title_include": ["product manager"]},
            },
        }
    )
    devops, product = config.searches
    assert (devops.title, product.title) == ("DevOps", "product")
    assert devops.filters.skills.have == {"AWS", "X"}
    assert not product.filters.skills.have
    assert product.filters.skip_german_ads
    assert len(product.filters.locations) == 1
    assert config.search("product") is product


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"searches": {}}, "at least one search"),
        ({"filters": {}}, "at least one search"),
        ({"searches": {"Dev Ops": {"title_include": ["x"]}}}, "lowercase"),
        ({"searches": {"devops": "x"}}, "must be a table"),
        (
            {"searches": {"devops": {"title_include": ["x"], "skill": []}}},
            "unknown setting 'skill'",
        ),
        ({"searches": {"devops": {"title_include": ["x"], "skills": "AWS"}}}, "must be a list"),
        ({"searches": {"devops": {"title_include": ["x"], "skills": [""]}}}, "cannot be empty"),
        ({"searches": {"devops": {}}}, "title_include needs"),
        ({**MINIMAL, "filters": {"title_include": ["x"]}}, r"\[searches"),
        ({**MINIMAL, "profile": {"skills": ["AWS"]}}, r"\[searches\.devops\]"),
    ],
)
def test_bad_searches_are_rejected(raw, message):
    with pytest.raises(ValueError, match=message):
        parse_config(raw)


def test_repository_config_builds_every_source(app_config):
    sources = build_sources(app_config)
    categories = app_config.feeds["weworkremotely"]["categories"]
    assert len(sources) == len(app_config.boards) + len(app_config.feeds) - 1 + len(categories)
    assert len({source.label for source in sources}) == len(sources)


def test_config_is_found_from_the_package(monkeypatch):
    monkeypatch.delenv("JOB_RADAR_CONFIG", raising=False)
    assert find_config_path().name == "job-radar.toml"


def test_environment_variable_overrides_the_path(monkeypatch, tmp_path):
    custom = tmp_path / "custom.toml"
    custom.write_text('[searches.sre]\ntitle_include = ["sre"]\n')
    monkeypatch.setenv("JOB_RADAR_CONFIG", str(custom))
    assert find_config_path() == custom


def test_defaults():
    config = parse_config(MINIMAL)
    assert config.boards == ()
    assert config.feeds == {}
    [search] = config.searches
    assert (search.name, search.title) == ("jobs", "jobs")
    assert search.filters.max_age_days == 45
    assert search.filters.skip_german_ads is False


def test_feeds_are_read_and_can_be_switched_off():
    config = parse_config(
        {
            **MINIMAL,
            "feeds": {
                "bundesagentur": {"searches": ["DevOps"], "days": 3},
                "jobicy": {"enabled": False, "tags": ["sre"]},
                "weworkremotely": {},
            },
        }
    )
    assert config.feeds == {
        "bundesagentur": {"searches": ["DevOps"], "days": 3},
        "weworkremotely": {},
    }


@pytest.mark.parametrize(
    ("feeds", "message"),
    [
        ({"indeed": {}}, "unknown feed"),
        ({"jobicy": {"tag": "sre"}}, "unknown setting 'tag'"),
        ({"bundesagentur": {"days": "two"}}, "days must be of type int"),
        ({"arbeitnow": True}, "must be a table"),
        ({"weworkremotely": {"categories": "product"}}, "categories must be of type list"),
    ],
)
def test_bad_feeds_are_rejected(feeds, message):
    with pytest.raises(ValueError, match=message):
        parse_config({**MINIMAL, "feeds": feeds})


@pytest.mark.parametrize(
    ("boards", "message"),
    [
        ([{"source": "workday", "id": "x"}], "source must be one of"),
        ([{"source": "greenhouse"}], "id is missing"),
        ([{"source": "lever", "id": "x", "region": "mars"}], "Lever region"),
        ([{"source": "ashby", "id": "x"}, {"source": "ashby", "id": "X"}], "listed twice"),
    ],
)
def test_bad_boards_are_rejected(boards, message):
    with pytest.raises(ValueError, match=message):
        parse_config({**MINIMAL, "boards": boards})


def test_max_per_run_must_be_positive():
    with pytest.raises(ValueError, match="max_per_run"):
        parse_config({**MINIMAL, "max_per_run": 0})
