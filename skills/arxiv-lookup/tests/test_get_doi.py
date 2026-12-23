"""``get_doi.py``'s output for the entries the arXiv API returns, and for bad arguments.

Run from the repository root:

    uv run --no-project --with arxiv --with pytest pytest skills/arxiv-lookup/tests

The API is replaced by a list of entries, so no test reaches the network.
"""

import runpy
import sys
from collections.abc import Callable, Iterator
from itertools import combinations
from pathlib import Path

import arxiv
import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "get_doi.py"

Entries = list[tuple[str, str | None]]
Outcome = tuple[str, str, int]


def api_answer(ids: list[str], entries: Entries) -> Entries:
    """The ``entries`` the API returns for ``ids``: for a bare ID, the latest version."""

    def split(entry: tuple[str, str | None]) -> tuple[str, int]:
        bare, version = entry[0].rsplit("v", 1)
        return bare, int(version)

    latest = {split(e)[0]: e[0] for e in sorted(entries, key=split)}
    returned = {latest.get(i, i) for i in ids}
    return [entry for entry in entries if entry[0] in returned]


@pytest.fixture
def searches(monkeypatch: pytest.MonkeyPatch) -> list[arxiv.Search]:
    """The searches the script made. Any search fails until ``run`` answers it."""
    made: list[arxiv.Search] = []

    def refuse(_client: arxiv.Client, search: arxiv.Search) -> Iterator[arxiv.Result]:
        raise AssertionError(f"unexpected request: {search}")

    monkeypatch.setattr(arxiv.Client, "results", refuse)
    return made


@pytest.fixture
def run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    searches: list[arxiv.Search],
) -> Callable[..., Outcome]:
    """Run the script on ``ids`` against ``entries``: stdout, stderr, exit code."""

    clients: list[arxiv.Client] = []

    def _run(*ids: str, entries: Entries | None = None) -> Outcome:
        clients.clear()
        if entries is not None:

            def answer(
                client: arxiv.Client, search: arxiv.Search
            ) -> Iterator[arxiv.Result]:
                # The wait between requests is kept per client.
                assert all(client is earlier for earlier in clients)
                clients.append(client)
                searches.append(search)
                return iter(
                    arxiv.Result(entry_id=f"http://arxiv.org/abs/{i}", doi=doi)
                    for i, doi in api_answer(search.id_list, entries)
                )

            monkeypatch.setattr(arxiv.Client, "results", answer)
        monkeypatch.setattr(sys, "argv", ["get_doi.py", *ids])
        code = 0
        try:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        except SystemExit as exc:
            assert isinstance(exc.code, int)
            code = exc.code
        out, err = capsys.readouterr()
        return out, err, code

    return _run


Run = Callable[..., Outcome]


def test_one_id_with_a_doi(run: Run) -> None:
    assert run("1207.7214", entries=[("1207.7214v2", "10.1/a")]) == ("10.1/a\n", "", 0)


def test_one_id_without_a_doi(run: Run) -> None:
    assert run("1706.03762", entries=[("1706.03762v7", None)]) == (
        "",
        "No journal DOI found for 1706.03762\n",
        1,
    )


def test_one_id_without_an_entry(run: Run) -> None:
    assert run("2409.99999", entries=[]) == ("", "Paper not found: 2409.99999\n", 1)


def test_several_ids_keep_their_order_in_one_request(
    run: Run, searches: list[arxiv.Search]
) -> None:
    ids = ["1207.7214", "2409.03108", "hep-th/9711200"]
    entries: Entries = [
        ("hep-th/9711200v3", "10.1/c"),
        ("2409.03108v2", "10.1/b"),
        ("1207.7214v2", "10.1/a"),
    ]
    assert run(*ids, entries=entries) == (
        "1207.7214\t10.1/a\n2409.03108\t10.1/b\nhep-th/9711200\t10.1/c\n",
        "",
        0,
    )
    [search] = searches
    assert search.id_list == ids


def test_many_ids_are_split_over_requests(
    run: Run, searches: list[arxiv.Search]
) -> None:
    bare = ["math/0309136", *(f"2401.{n:05d}" for n in range(1, 249))]
    entries: Entries = [(f"{i}v2", f"10.1/{i}") for i in bare]
    # Sent in the last request, an older version must not replace the DOI that the
    # first gave its bare ID, and a paper already sent must not be sent again.
    entries.append(("2401.00001v1", "10.1/old"))
    ids = [*bare, "2401.00001v1", "math.GT/0309136"]
    assert run(*ids, entries=entries) == (
        "".join(f"{i}\t10.1/{i}\n" for i in bare)
        + "2401.00001v1\t10.1/old\nmath.GT/0309136\t10.1/math/0309136\n",
        "",
        0,
    )
    assert [len(search.id_list) for search in searches] == [100, 100, 50]
    # A lower max_results would drop entries without an error.
    assert all(search.max_results == 100 for search in searches)


def test_an_id_without_a_doi_leaves_its_column_empty(run: Run) -> None:
    entries: Entries = [("1706.03762v7", None), ("1207.7214v2", "10.1/a")]
    assert run("1207.7214", "1706.03762", entries=entries) == (
        "1207.7214\t10.1/a\n1706.03762\t\n",
        "",
        1,
    )


def test_an_id_without_an_entry_is_named_on_stderr(run: Run) -> None:
    entries: Entries = [("1207.7214v2", "10.1/a")]
    assert run("2409.99999", "1207.7214", entries=entries) == (
        "2409.99999\t\n1207.7214\t10.1/a\n",
        "Paper not found: 2409.99999\n",
        1,
    )


def test_a_paper_given_more_than_once_is_sent_once_and_gets_a_line_each_time(
    run: Run, searches: list[arxiv.Search]
) -> None:
    entries: Entries = [("math/0309136v1", "10.1/a")]
    assert run("math/0309136", "math.GT/0309136", "math/0309136", entries=entries) == (
        "math/0309136\t10.1/a\nmath.GT/0309136\t10.1/a\nmath/0309136\t10.1/a\n",
        "",
        0,
    )
    assert searches[0].id_list == ["math/0309136"]


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("v9", ["10.1/v9", None])
@pytest.mark.parametrize("v10", ["10.1/v10", None])
def test_each_version_gets_its_own_doi(
    run: Run, v9: str | None, v10: str | None, step: int
) -> None:
    """Every selection of the IDs below, with every mix of versions that have a DOI."""
    entries: Entries = [("2409.03108v9", v9), ("2409.03108v10", v10)]
    dois = {"2409.03108": v10, "2409.03108v9": v9, "2409.03108v10": v10}
    known = [*dois, "2409.03108v11", "2409.99999"]
    for size in range(1, len(known) + 1):
        for ids in combinations(known, size):
            found = [dois.get(i) or "" for i in ids]
            err = "".join(f"Paper not found: {i}\n" for i in ids if i not in dois)
            if size > 1:
                out = "".join(f"{i}\t{doi}\n" for i, doi in zip(ids, found))
            else:
                out = f"{found[0]}\n" if found[0] else ""
                if not found[0] and not err:
                    err = f"No journal DOI found for {ids[0]}\n"
            expected = (out, err, 0 if all(found) else 1)
            assert run(*ids, entries=entries[::step]) == expected


@pytest.mark.parametrize(
    ("given", "sent", "entry"),
    [
        ("math.GT/0309136", "math/0309136", "math/0309136v1"),
        ("math.GT/0309136v1", "math/0309136v1", "math/0309136v1"),
        ("cond-mat.str-el/0601234", "cond-mat/0601234", "cond-mat/0601234v1"),
        # The archive's own "v" is not a version.
        ("solv-int/9901001", "solv-int/9901001", "solv-int/9901001v1"),
    ],
)
def test_old_style_ids_are_sent_without_a_subject_class(
    run: Run, searches: list[arxiv.Search], given: str, sent: str, entry: str
) -> None:
    entries: Entries = [(entry, "10.1/a"), ("1207.7214v2", "10.1/b")]
    assert run(given, "1207.7214", entries=entries) == (
        f"{given}\t10.1/a\n1207.7214\t10.1/b\n",
        "",
        0,
    )
    assert searches[0].id_list == [sent, "1207.7214"]


@pytest.mark.parametrize(
    "bad",
    [
        "not-an-id",
        "hep-th/971120",
        "arXiv:1207.7214",
        "https://arxiv.org/abs/1207.7214",
        "10.48550/arXiv.1207.7214",
        "1207.7214,2409.03108",
    ],
)
def test_a_malformed_argument_is_named_and_nothing_is_sent(run: Run, bad: str) -> None:
    named = f"Not an arXiv ID: {bad}\n"
    assert run(bad) == ("", named, 1)
    assert run("1207.7214", bad, "junk") == (
        "",
        f"{named}Not an arXiv ID: junk\n",
        1,
    )


def test_no_argument_prints_the_usage(run: Run) -> None:
    out, err, code = run()
    assert (out, code) == ("", 1)
    assert err.startswith("Usage: ")
