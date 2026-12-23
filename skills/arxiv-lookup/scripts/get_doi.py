#!/usr/bin/env python3
"""Get the journal DOIs of arXiv papers by their IDs."""

import re
import sys

import arxiv

_ARXIV_ID = re.compile(
    r"(?:[0-9]{4}\.[0-9]{4,5}"
    r"|[a-z]+(?:-[a-z]+)?(?:\.[A-Za-z]+(?:-[A-Za-z]+)*)?/[0-9]{7})"
    r"(?:v[0-9]+)?"
)

# The API finds "math.GT/0309136" only as "math/0309136".
_SUBJECT_CLASS = re.compile(r"\.[A-Za-z-]+(?=/)")


def get_dois(arxiv_ids: list[str]) -> dict[str, str | None]:
    """Map each ID that arXiv has an entry for to its journal DOI, or to None.

    An ID without a version gets the DOI of the latest version returned.
    """
    sent = {given: _SUBJECT_CLASS.sub("", given) for given in arxiv_ids}
    # max_results defaults to 100, which would drop the rest without an error.
    search = arxiv.Search(id_list=list(dict.fromkeys(sent.values())), max_results=None)
    # Entries come back in an order of the API's own, each with its version.
    dois: dict[str, str | None] = {}
    latest: dict[str, int] = {}
    for result in arxiv.Client().results(search):
        versioned = result.get_short_id()
        bare, version = versioned.rsplit("v", 1)
        dois[versioned] = result.doi
        if int(version) > latest.get(bare, 0):
            latest[bare] = int(version)
            dois[bare] = result.doi
    return {given: dois[asked] for given, asked in sent.items() if asked in dois}


def main() -> None:
    arxiv_ids = sys.argv[1:]
    if not arxiv_ids:
        print(f"Usage: {sys.argv[0]} <arxiv_id> [<arxiv_id> ...]", file=sys.stderr)
        sys.exit(1)

    # One malformed ID makes the API reject the whole request.
    malformed = [i for i in arxiv_ids if not _ARXIV_ID.fullmatch(i)]
    if malformed:
        for arxiv_id in malformed:
            print(f"Not an arXiv ID: {arxiv_id}", file=sys.stderr)
        sys.exit(1)

    dois = get_dois(arxiv_ids)
    for arxiv_id in arxiv_ids:
        if arxiv_id not in dois:
            print(f"Paper not found: {arxiv_id}", file=sys.stderr)

    if len(arxiv_ids) > 1:
        for arxiv_id in arxiv_ids:
            print(f"{arxiv_id}\t{dois.get(arxiv_id) or ''}")
    else:
        [arxiv_id] = arxiv_ids
        if dois.get(arxiv_id):
            print(dois[arxiv_id])
        elif arxiv_id in dois:
            print(f"No journal DOI found for {arxiv_id}", file=sys.stderr)

    if not all(dois.get(arxiv_id) for arxiv_id in arxiv_ids):
        sys.exit(1)


if __name__ == "__main__":
    main()
