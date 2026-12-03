from __future__ import annotations

from datetime import timedelta

import pytest

from conftest import NOW, make_job
from jobradar.filters import (
    FilterConfig,
    apply_filters,
    classify_sponsorship,
    language_flags,
    location_ok,
    prefilter,
    title_ok,
)
from jobradar.models import (
    SPONSORSHIP_EXCLUDED,
    SPONSORSHIP_OFFERED,
    SPONSORSHIP_UNCLEAR,
    SPONSORSHIP_UNKNOWN,
)


@pytest.mark.parametrize(
    "title",
    [
        "DevOps Engineer",
        "Senior DevSecOps Engineer",
        "Senior Site Reliability Engineer - Access Team",
        "SRE II",
        "Senior Platform Engineer - Observability",
        "Infrastructure Developer (Go)",
        "Senior Engineer, Infrastructure Platform",
        "AI Infrastructure Engineer",
        "Cloud Support Engineer",
        "Cloud Security Engineer",
        "Senior Linux Infrastructure Engineer",
        "Kubernetes Engineer",
        "Release Engineer",
        "Software Engineer, Infrastructure",
        "Systemadministrator Linux (m/w/d)",
        "Linux-Administrator (m/w/d)",
        "Junior DevOps Engineer",
        "Graduate Cloud Engineer",
        "MLOps Engineer",
        "Cloud Architect",
        "Azure Engineer",
        "Sysadmin",
        "HPC Systems Administrator",
        "Senior Systems Engineer Linux (m/w/d)",
        "System Engineer | Web Hosting | Based in Lithuania",
        "Junior System Engineer | Network team",
        "IT Systems Engineer",
    ],
)
def test_titles_that_match(app_config, title):
    assert title_ok(make_job(title=title), app_config.search("devops").filters)


@pytest.mark.parametrize(
    "title",
    [
        "Account Executive, Platforms (Nordic Region)",
        "Engineering Manager, Infrastructure - Infrastructure Platform",
        "Staff Software Engineer - Databases SRE | Germany | Remote",
        "Cloud Alliances Business Development Lead",
        "Backend Engineer, Create: Repository Management",
        "IT Solutions Engineer - Google Cloud",
        "Embedded & Desktop Linux Systems Engineer - Optimisation",
        "Director, Product Management - Cloud Security and Shared Capabilities",
        "Working Student DevOps",
        "Associate Director, Maintenance and Reliability Engineering",
        "Flight Control Systems Engineer",
        "Avionics Systems Engineer",
        "Lead Systems Engineer (d/f/m) Ground Support Systems",
        "Software System Engineer MRI (f/m/d)",
        "Senior Financial Systems Engineer (m/f/d)",
        "Presales Systems Engineer - Southern Germany",
        "Senior DevOps Engineer - Repository Migration (Freelance)",
        "Solutions Engineer, Cloud Infrastructure",
        "Senior Mobile Engineer - React Native, Platform/Infrastructure (all genders)",
        "Product Owner - Cloud Platform",
    ],
)
def test_titles_that_do_not_match(app_config, title):
    assert not title_ok(make_job(title=title), app_config.search("devops").filters)


@pytest.mark.parametrize(
    ("locations", "remote", "title"),
    [
        (["Berlin"], None, "DevOps Engineer"),
        (["München"], None, "DevOps Engineer"),
        (["Vilnius, Lithuania"], None, "DevOps Engineer"),
        (["Bucharest"], None, "DevOps Engineer"),
        (["Amsterdam"], None, "DevOps Engineer"),
        (["Home based - Worldwide"], None, "Cloud Support Engineer"),
        (["Remote, EMEA"], None, "SRE"),
        (["EMEA"], True, "SRE"),
        (["Germany (Remote)"], None, "SRE"),
        ([], None, "Senior SRE | Ireland | Remote"),
        (["Karlsruhe"], None, "DevOps Engineer"),
        (["London, England"], None, "DevOps Engineer"),
        (["Edinburgh, Scotland, United Kingdom"], None, "DevOps Engineer"),
        (["Cardiff"], None, "DevOps Engineer"),
        (["Belfast"], None, "DevOps Engineer"),
        (["Remote, UK"], None, "SRE"),
        (["Toronto, Ontario, Canada"], None, "DevOps Engineer"),
        (["Remote (Canada)"], None, "SRE"),
        (["Montréal, QC"], None, "SRE"),
        (["Vancouver, BC"], None, "Platform Engineer"),
        (["Remote or Mississauga"], None, "Jr Software Engineer (SRE)"),
    ],
)
def test_locations_that_match(app_config, locations, remote, title):
    job = make_job(locations=locations, remote=remote, title=title)
    assert location_ok(job, app_config.search("devops").filters)


@pytest.mark.parametrize(
    "locations",
    [
        ["Remote, United States"],
        ["Barcelona"],
        ["Remote, Europe"],
        ["Cambridge, MA"],
        ["New York, NY"],
        ["Sydney, New South Wales, Australia"],
        ["Melbourne, Victoria, Australia"],
        ["Hamilton, New Zealand"],
        ["Ontario, California"],
        ["Hybrid"],
        ["EMEA"],  # on-site in an unnamed EMEA office is not enough
        [],
    ],
)
def test_locations_that_do_not_match(app_config, locations):
    assert not location_ok(make_job(locations=locations), app_config.search("devops").filters)


def test_location_terms_respect_word_boundaries():
    filters = FilterConfig.from_lists(title_include=["devops"], locations=["cork"])
    assert location_ok(make_job(locations=["Cork, Ireland"]), filters)
    assert not location_ok(make_job(locations=["New Corktown"]), filters)


def test_empty_location_rules_accept_everything():
    filters = FilterConfig.from_lists(title_include=["devops"])
    assert location_ok(make_job(locations=["Tokyo"]), filters)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("We offer visa sponsorship and a relocation package.", SPONSORSHIP_OFFERED),
        ("We will help you relocate to Berlin.", SPONSORSHIP_OFFERED),
        ("EU Blue Card applications are welcome.", SPONSORSHIP_OFFERED),
        ("Unfortunately we cannot offer visa sponsorship for this role.", SPONSORSHIP_EXCLUDED),
        ("We are not able to sponsor visas.", SPONSORSHIP_EXCLUDED),
        (
            "We\N{RIGHT SINGLE QUOTATION MARK}re unable to sponsor work permits.",
            SPONSORSHIP_EXCLUDED,
        ),
        (
            "This role doesn\N{RIGHT SINGLE QUOTATION MARK}t offer relocation or visa sponsorship.",
            SPONSORSHIP_EXCLUDED,
        ),
        ("Visa sponsorship is not available.", SPONSORSHIP_EXCLUDED),
        ("You must already have the right to work in the Netherlands.", SPONSORSHIP_EXCLUDED),
        ("EU citizens only.", SPONSORSHIP_EXCLUDED),
        ("This position requires an existing work permit.", SPONSORSHIP_EXCLUDED),
        ("The role requires work authorization in Ireland.", SPONSORSHIP_EXCLUDED),
        (
            "We offer relocation support. You must be authorised to work in the EU.",
            SPONSORSHIP_UNCLEAR,
        ),
        ("This position is not eligible for visa sponsorship.", SPONSORSHIP_EXCLUDED),
        (
            "You must be work authorized in the United States without the need for new visa "
            "sponsorship.",
            SPONSORSHIP_EXCLUDED,
        ),
        ("You'll need to have the independent right to work in the UK.", SPONSORSHIP_EXCLUDED),
        ("We are not a licensed visa sponsor.", SPONSORSHIP_EXCLUDED),
        ("Tier 2 sponsorship is available for this role.", SPONSORSHIP_OFFERED),
        ("We hold a Skilled Worker sponsor licence.", SPONSORSHIP_OFFERED),
        ("We support LMIA applications for this role.", SPONSORSHIP_OFFERED),
        ("This position is LMIA-approved.", SPONSORSHIP_OFFERED),
        ("LMIA sponsorship is available.", SPONSORSHIP_OFFERED),
        ("We hire internationally through the Global Talent Stream.", SPONSORSHIP_OFFERED),
        ("We are unable to support an LMIA for this position.", SPONSORSHIP_EXCLUDED),
        ("This role is not eligible for LMIA.", SPONSORSHIP_EXCLUDED),
        ("LMIA support is not available.", SPONSORSHIP_EXCLUDED),
        ("Applicants must be Canadian citizens or permanent residents.", SPONSORSHIP_EXCLUDED),
        ("You must be legally eligible to work in Canada.", SPONSORSHIP_EXCLUDED),
        (
            "Candidates must be eligible to access this technology under U.S. export laws "
            "without sponsorship for an export license.",
            SPONSORSHIP_UNKNOWN,
        ),
        ("Join our friendly team in Berlin.", SPONSORSHIP_UNKNOWN),
        ("", SPONSORSHIP_UNKNOWN),
    ],
)
def test_sponsorship_classification(text, expected):
    assert classify_sponsorship(text) == expected


def test_language_flags(app_config):
    assert language_flags("Fluent German is a must.", app_config.search("devops").filters) == [
        "Asks for German"
    ]
    assert language_flags("Dutch: C1 level required.", app_config.search("devops").filters) == [
        "Asks for Dutch"
    ]
    assert language_flags(
        "Bilingual (French and English).", app_config.search("devops").filters
    ) == ["Asks for French"]
    assert (
        language_flags("Gute Deutschkenntnisse are nice.", app_config.search("devops").filters)
        == []
    )
    assert language_flags("We speak English.", app_config.search("devops").filters) == []


def test_ad_written_in_german_is_flagged(app_config):
    german = (
        "Wir suchen für unser Team eine Person, die mit uns die Plattform weiterentwickelt. "
        "Du arbeitest mit Kubernetes und Terraform und bist für die Automatisierung der "
        "Infrastruktur zuständig. Wir bieten dir ein Umfeld, in dem du mit uns wächst und "
        "die Zukunft der Firma mitgestaltest. Das ist nicht nur ein Job, sondern eine Chance "
        "für dich und für uns. Bei uns bekommst du eine faire Bezahlung und ein tolles Team."
    )
    assert "Ad is in German" in language_flags(german, app_config.search("devops").filters)


def test_apply_filters_end_to_end(app_config):
    jobs = [
        make_job(job_id="1", description="We offer visa sponsorship."),
        make_job(job_id="2", description="We cannot offer visa sponsorship."),
        make_job(job_id="3", title="Account Executive"),
        make_job(job_id="4", locations=["Paris"]),
        make_job(job_id="5", source="arbeitnow", published_at=NOW - timedelta(days=90)),
        make_job(job_id="6", published_at=None),
    ]
    matched = apply_filters(jobs, app_config.search("devops").filters, now=NOW)
    assert [job.job_id for job in matched] == ["1", "6"]
    assert matched[0].sponsorship == SPONSORSHIP_OFFERED


def test_excluded_jobs_can_be_kept():
    filters = FilterConfig.from_lists(title_include=["devops"], drop_if_sponsorship_excluded=False)
    job = make_job(description="No visa sponsorship.")
    assert apply_filters([job], filters, now=NOW)[0].sponsorship == SPONSORSHIP_EXCLUDED


def test_invalid_pattern_is_reported():
    with pytest.raises(ValueError, match="Invalid title pattern"):
        FilterConfig.from_lists(title_include=["(unclosed"])


GERMAN_TEXT = (
    "Wir suchen für unser Team eine Person, die mit uns die Plattform weiterentwickelt. "
    "Du arbeitest mit Kubernetes und Terraform und bist für die Automatisierung der "
    "Infrastruktur zuständig. Wir bieten dir ein Umfeld, in dem du mit uns wächst und "
    "die Zukunft der Firma mitgestaltest. Das ist nicht nur ein Job, sondern eine Chance "
    "für dich und für uns. Bei uns bekommst du eine faire Bezahlung und ein tolles Team."
)


def test_german_ads_are_skipped_only_when_asked():
    keep = FilterConfig.from_lists(title_include=["devops"])
    skip = FilterConfig.from_lists(title_include=["devops"], skip_german_ads=True)
    jobs = [
        make_job(job_id="1", description=GERMAN_TEXT),
        make_job(job_id="2", description="We speak English."),
    ]
    assert [job.job_id for job in apply_filters(jobs, keep, now=NOW)] == ["1", "2"]
    assert [job.job_id for job in apply_filters(jobs, skip, now=NOW)] == ["2"]


def test_prefilter_works_without_the_ad_text():
    filters = FilterConfig.from_lists(title_include=["devops"], locations=["berlin"])
    jobs = [
        make_job(job_id="1", description=""),
        make_job(job_id="2", title="Chef"),
        make_job(job_id="3", locations=["Paris"]),
        make_job(job_id="4", source="arbeitnow", published_at=NOW - timedelta(days=90)),
    ]
    assert [job.job_id for job in prefilter(jobs, filters, now=NOW)] == ["1"]


def test_the_age_limit_only_applies_to_feeds(app_config):
    years_ago = NOW - timedelta(days=900)
    board_job = make_job(job_id="1", published_at=years_ago)
    feed_job = make_job(job_id="2", source="arbeitnow", board="feed", published_at=years_ago)
    matched = prefilter([board_job, feed_job], app_config.search("devops").filters, now=NOW)
    assert [job.job_id for job in matched] == ["1"]


@pytest.mark.parametrize(
    "title",
    [
        "Product Manager",
        "Senior Product Manager, Payments",
        "Associate Product Manager",
        "Technical Product Manager - Developer Platform",
        "Lead Product Manager",
        "Product Owner (m/w/d)",
        "Produktmanager (m/w/d)",
    ],
)
def test_product_titles_that_match(app_config, title):
    assert title_ok(make_job(title=title), app_config.search("product").filters)


@pytest.mark.parametrize(
    "title",
    [
        "Group Product Manager",
        "Principal Product Manager",
        "Staff Product Manager, Search",
        "Director of Product Management",
        "VP Product Management",
        "Product Manager Intern",
        "Working Student Product Owner",
        "Freelance Product Owner",
        "Product Marketing Manager",
        "Project Manager",
        "Senior Product Designer",
    ],
)
def test_product_titles_that_do_not_match(app_config, title):
    assert not title_ok(make_job(title=title), app_config.search("product").filters)
