"""Run the detectors and write what they find into the flag table.

    python -m ml.write_flags
    python -m ml.write_flags --from-database
    python -m ml.write_flags --database-url postgresql+psycopg://... --dry-run

This is the batch job that connects `ml/detectors` to the application. Until it runs, the
integrity board is empty and the player profile's flag banner never appears, because the API
reads flags from a table rather than computing them per request (see
`apps/api/app/services/flags.py` for why).

Where the input comes from
--------------------------
The detectors read the JSON export produced by `data.pipelines.synthetic.generate`, and the
flags are written to the database. Those two have to describe the same population, which they
do because the generator writes both from one run with the same player ids. Running this
against a database loaded from a different seed would attach flags to the wrong people, so the
job checks that the player ids it is about to write actually exist and refuses rather than
inserting orphans.

`--from-database` reads the database itself instead: it exports it (ml/export_db.py) to a
temporary folder, runs the detectors on that, and deletes the folder. Use it whenever players
have been added through the app since the generator ran; the generator's export does not hold
them, so they are never checked. It is the detector run the demo uses (docs/demo.md).

    TODO(ml): a database-backed FeatureSet, so this reads the same rows the API serves instead
    of relying on an export being in step. That is the right shape once there is real ingest,
    and it is not worth building while the only source is a generator that writes both.

Breakouts are the exception: league seasons are only in the database, so they are always read
from it, by the function the scout's home uses (`app/services/pro.py`, `latest_breakouts`). They
are written for the synthetic league only (`BREAKOUT_SOURCES`), whatever else is loaded.

Consent
-------
Overlooked-talent and breakout flags are analytics about a child, so they are written only for
players whose analytics consent is in effect on the day of the run, by the same rule the API
applies when it reads them (`flags.TALENT_TYPES`, `access.consent_subquery`). Integrity flags
(fraud, duplicate) are written regardless: withdrawing analytics consent must not hide a
falsified record from review, which is the API's rule too. A talent flag written before a
withdrawal is left in place; the API stops showing it, and shows it again if consent is
granted again.

    TODO(ml): players without analytics consent still count toward the cohort reference the
    detectors compare everyone with, because the reference is built from the export. The API's
    own cohort reference already leaves them out. Fixing this belongs with the database-backed
    FeatureSet above.

Duplicates and the identity engine
----------------------------------
Duplicate cases come from two places: the duplicate rule (ml/detectors/duplicate.py, the v1
detector graded in ml/run_eval.py) and the identity engine (ml/identity), which also finds the
same person spelled in Latin, without a date of birth, or at another club, and the same
professional in two data sources. A pair both find is one case, with the engine's probability.
The engine proposes and a person decides: confirming a case on the integrity board merges the
two records (apps/api/app/services/merge.py), and the merge can be undone.

A name on a public squad list (data/pipelines/egypt) opens no case without a birthday (`too_thin`).

Reruns
------
Safe to run repeatedly. Every flag carries a `dedupe_key`, so a case already raised is
recognised rather than duplicated, and a case a reviewer already dismissed is not raised
again. See `make_dedupe_key` in the API's flag service for what the key does and does not
cover.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_DATA_DIR = Path("data/pipelines/synthetic/out")
DEFAULT_DATABASE_URL = "postgresql+psycopg://northstar:northstar@localhost:5432/northstar"

# Bumped when a detector's behaviour changes. Stored on every flag, because a score computed
# six months from now has to be able to say which model produced the flags it is scoring.
# v2: the identity engine raises duplicate cases too. v3: overlooked talent in place of late
# bloomers. v4: breakouts.
DETECTOR_VERSION = "v4"

# The league sources a breakout may be flagged from: the synthetic league, which its loader writes
# as "api" (data/pipelines/synthetic/pro_league.py). With realistic chance in each player's numbers
# most of the detector's flags are wrong (ml/README.md, "Pro tier"), so a real league's source is
# added here only after the detector has been measured on that league's own consecutive seasons.
BREAKOUT_SOURCES = frozenset({"api"})


def _bootstrap_api_path() -> None:
    """Put `apps/api` on the path so the ORM models can be imported.

    Same approach as `data/pipelines/synthetic/orm.py`: apps/api is not an installed package,
    so it is located from the repo root. Importing `app.db` constructs an Engine but opens no
    connection, so this is safe with no database running.
    """
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "apps" / "api").is_dir() and (parent / "ml").is_dir():
            api_dir = parent / "apps" / "api"
            if str(api_dir) not in sys.path:
                sys.path.insert(0, str(api_dir))
            return
    raise RuntimeError(f"Could not locate the repository root from {here}.")


def _identity_tables(data_dir: Path) -> dict[str, list[dict]]:
    """The three tables the identity engine reads, from the same export as the detectors."""
    import json

    out = {}
    for name in ("players", "affiliations", "organizations"):
        path = data_dir / f"{name}.json"
        out[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return out


def withheld_for_consent(flag_type: str, player_id: str, analytics: set[str], talent_types) -> bool:
    """True when a flag must not be written because it is analytics the player has not consented to."""
    return flag_type in talent_types and player_id not in analytics


def too_thin(pair: tuple[str, str], squad_lists: dict[str, bool]) -> bool:
    """True when nobody should be asked whether two records are one person: one is only a name on
    a public squad list (data/pipelines/egypt). `squad_lists` maps those records to whether a
    birthday is known. Common names make strangers look alike, so without a birthday there is no
    case, and two squad entries are never one: the loader has settled that."""
    listed = [p for p in pair if p in squad_lists]
    return len(listed) == 2 or any(not squad_lists[p] for p in listed)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="write_flags",
        description="Run the detectors and write their findings to the flag table.",
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--database-url", default=DEFAULT_DATABASE_URL)
    parser.add_argument(
        "--from-database",
        action="store_true",
        help="Read the players from the database (exported to a temporary folder), not --data-dir.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be written and roll back.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.from_database:
        return _run(args)

    import tempfile

    from ml.export_db import export

    # Outside the repository, and deleted afterwards: on a machine with real data, the export
    # is real data (see ml/export_db.py).
    with tempfile.TemporaryDirectory(prefix="northstar-flags-") as tmp:
        export(args.database_url, Path(tmp))
        args.data_dir = Path(tmp)
        return _run(args)


def _run(args: argparse.Namespace) -> int:
    if not (args.data_dir / "players.json").exists():
        print(
            f"No dataset at {args.data_dir}. Generate one first:\n"
            f"  python -m data.pipelines.synthetic.generate",
            file=sys.stderr,
        )
        return 1

    _bootstrap_api_path()

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.models.enums import FlagType
    from app.models.enums import ConsentPurpose
    from app.models.player import Player
    from app.services import flags as flag_service
    from app.services import pro as pro_service
    from app.services.access import consent_subquery

    from ml.detectors import duplicate, fraud, overlooked
    from ml.detectors.features import FeatureSet
    from ml.identity import engine as identity

    features = FeatureSet(args.data_dir)

    engine = create_engine(args.database_url, future=True)
    written = {"created": 0, "existing": 0, "skipped": 0, "withheld": 0, "identity": 0, "withdrawn": 0}

    with Session(engine) as session:
        known = {
            str(player_id)
            for player_id in session.execute(select(Player.id)).scalars()
        }
        if not known:
            print(
                "The database has no players. Load the dataset first:\n"
                "  python -m data.pipelines.synthetic.generate --database-url ... --truncate",
                file=sys.stderr,
            )
            return 1

        overlap = len(known & set(features.players))
        if overlap == 0:
            print(
                f"None of the {len(features.players)} players in {args.data_dir} exist in the "
                f"database. The export and the database are from different runs; regenerate "
                f"one of them rather than writing flags onto the wrong people.",
                file=sys.stderr,
            )
            return 1
        print(f"{overlap} of {len(features.players)} exported players found in the database")
        squad_lists = {
            str(player_id): born is not None
            for player_id, born in session.execute(select(Player.id, Player.date_of_birth).where(
                Player.external_ids.has_key("egypt")))
        }
        analytics = {
            str(player_id)
            for player_id in session.execute(
                consent_subquery(ConsentPurpose.ANALYTICS.value)
            ).scalars()
        }

        def raise_flag(player_id: str, **kwargs) -> None:
            if player_id not in known:
                written["skipped"] += 1
                return
            if withheld_for_consent(
                kwargs["flag_type"], player_id, analytics, flag_service.TALENT_TYPES
            ):
                written["withheld"] += 1
                return
            _, created = flag_service.upsert(
                session,
                player_id=player_id,
                detector_name=kwargs.pop("detector_name"),
                detector_version=DETECTOR_VERSION,
                **kwargs,
            )
            written["created" if created else "existing"] += 1

        # Overlooked talent. One case per player: the claim is about the player, not about an
        # event, so the fingerprint is empty and a rerun recognises the same case. It is a
        # ranking, so players who have dropped out of it since the last run are taken off. A
        # record in doubt is left out too: flags from earlier runs, and the rows this run reads
        # that cannot be true.
        doubted = {str(pid) for pid in session.execute(flag_service.doubted_players()).scalars()}
        doubted |= fraud.detect_impossible_metrics(features).keys()
        doubted |= fraud.detect_result_contradictions(features).keys()
        found = overlooked.detect(features, doubted=frozenset(doubted))
        for f in found:
            raise_flag(
                f.player_id,
                flag_type=FlagType.OVERLOOKED.value,
                reason=f.reason,
                evidence={"rank": f.rank, "pool": f.pool, "points": f.points},
                detector_name="overlooked",
            )
        written["withdrawn"] = flag_service.withdraw_unlisted(
            session, FlagType.OVERLOOKED.value, {f.player_id for f in found})

        # Breakouts in the latest league season. A season is a new claim, so it is the fingerprint: a
        # breakout someone dismissed last year does not hide this year's.
        breakouts, season = pro_service.latest_breakouts(session, BREAKOUT_SOURCES)
        for b in breakouts:
            raise_flag(
                b.player_id,
                flag_type=FlagType.BREAKOUT.value,
                reason=f"Stepped up in {b.season}: {b.reason}.",
                fingerprint=f"season:{b.season}",
                evidence={"season": b.season, "score": b.score, "points": [
                    f"Minutes played: {b.minutes_before} the season before, {b.minutes_after} in {b.season}",
                ]},
                detector_name="breakout",
            )
        written["breakouts"] = len(breakouts)
        written["withdrawn_breakouts"] = flag_service.withdraw_unlisted(
            session, FlagType.BREAKOUT.value, {b.player_id for b in breakouts}, f"season:{season}")

        # Fraud. The two rules are separate cases with separate evidence, because one is a
        # statistical claim and the other is arithmetic, and a reviewer treats them
        # differently. The fingerprint keeps them apart.
        for player_id, reason in fraud.detect_age_misrepresentation(features).items():
            pf = features.players[player_id]
            raise_flag(
                player_id,
                flag_type=FlagType.FRAUD.value,
                reason=reason,
                fingerprint="age_misrepresentation",
                evidence={
                    "points": [
                        f"Height {pf.height_z_mean:+.2f} SD from the median for the recorded "
                        f"age of {pf.stated_age:.0f}",
                        (
                            f"Growth rate {pf.velocity_z:+.2f} SD against that age group"
                            if pf.velocity_z is not None
                            else "No usable growth rate, this rests on size alone"
                        ),
                        (
                            f"Output for the time played {pf.output_z:+.2f} SD against that "
                            f"age group"
                            if pf.output_z is not None
                            else "Not enough playing time on record to read output"
                        ),
                        "Body and recorded date of birth disagree",
                    ]
                },
                detector_name="fraud.age_misrepresentation",
            )

        for player_id, reason in fraud.detect_impossible_metrics(features).items():
            pf = features.players[player_id]
            rows = fraud.impossible_rows(pf)
            raise_flag(
                player_id,
                flag_type=FlagType.FRAUD.value,
                reason=reason,
                # The offending rows are the case. A different set of bad rows is a different
                # case and should be raised even if an earlier one was dismissed.
                fingerprint="impossible:" + ",".join(sorted(entry_id for entry_id, _ in rows)),
                evidence={
                    "points": [
                        f"{len(rows)} performance rows break arithmetic",
                        *sorted({description for _, description in rows}),
                        "All self-submitted and unvalidated",
                    ]
                },
                detector_name="fraud.impossible_metrics",
            )

        # Table tennis results the opponent's own row contradicts. The rows of the disputed
        # matches are the case: a new dispute is a new case even if an earlier one was dismissed.
        disputed: dict[str, list[str]] = {}
        for a, b in fraud.contradicting_matches(features):
            for row in (a, b):
                disputed.setdefault(str(row["player_id"]), []).append(str(row["id"]))
        for player_id, reason in fraud.detect_result_contradictions(features).items():
            rows = sorted(disputed.get(player_id, []))
            raise_flag(
                player_id,
                flag_type=FlagType.FRAUD.value,
                reason=reason,
                fingerprint="mirror:" + ",".join(rows),
                evidence={
                    "points": [
                        f"{len(rows)} match row(s) the opponent's own row of the same match "
                        f"contradicts",
                        "Same date, and each row names the other player",
                        "The disputed row is self-submitted and unvalidated",
                    ]
                },
                detector_name="fraud.result_contradiction",
            )

        # Duplicates: the rule (v1) and the identity engine (ml/identity), one case per pair.
        # Written once per pair rather than once per record, with the partner on
        # `related_player_id` so the integrity board can render the field-by-field diff. A pair
        # both find is one case, with the engine's probability and evidence.
        rule_pairs = {}
        for (a, b), reason in duplicate.detect_pairs(features).items():
            # A merged record is a duplicate already resolved. The detector does not read
            # status (so its evaluation cannot score by reading the answer), but a case naming
            # one could not be acted on: there is nothing left to merge.
            if any(features.players[pid].player.get("status") == "merged" for pid in (a, b)):
                continue
            rule_pairs[(a, b)] = reason
        links, records = identity.propose(_identity_tables(args.data_dir))
        engine_pairs = {tuple(sorted((s.a, s.b))): s for s in links}

        for pair in sorted(set(rule_pairs) | set(engine_pairs)):
            a, b = pair
            if too_thin(pair, squad_lists):
                continue
            scored = engine_pairs.get(pair)
            if scored is None:
                raise_flag(
                    a,
                    flag_type=FlagType.DUPLICATE.value,
                    reason=rule_pairs[pair],
                    # Both directions of the same pair are one case.
                    fingerprint="pair:" + "|".join(pair),
                    evidence={
                        "points": [
                            "Names match after normalising Arabic spelling",
                            "Dates of birth are the same or a few days apart",
                            "Same sex and sport",
                        ]
                    },
                    related_player_id=b,
                    detector_name="duplicate",
                )
                continue
            points = identity.evidence(scored, records[a], records[b])
            if pair in rule_pairs:
                points.append("The duplicate rule (v1) found this pair too")
            points.append(
                "The probability is the identity engine's. Its accuracy is measured on generated "
                "data (ml/README.md); on real professionals it is not yet measured, so check the "
                "records before merging."
            )
            raise_flag(
                a,
                flag_type=FlagType.DUPLICATE.value,
                reason=(
                    f"These two records are probably the same person "
                    f"(probability {scored.probability:.2f})."
                ),
                fingerprint="pair:" + "|".join(pair),
                evidence={"points": points, "levels": scored.levels},
                confidence=round(scored.probability, 4),
                related_player_id=b,
                detector_name="identity",
            )
            written["identity"] += 1

        dropped = flag_service.purge_merged_player_flags(session)

        if args.dry_run:
            session.rollback()
            print("dry run, rolled back")
        else:
            session.commit()

    print(
        f"flags raised {written['created']}, already present {written['existing']}, "
        f"skipped (not in database) {written['skipped']}, "
        f"withheld (no analytics consent) {written['withheld']}, "
        f"closed against merged records {dropped}, "
        f"overlooked talent no longer on the list {written['withdrawn']}; "
        f"breakouts {written['breakouts']}, no longer on the list {written['withdrawn_breakouts']}; "
        f"duplicate cases from the identity engine {written['identity']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
