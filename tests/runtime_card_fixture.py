"""Give generated test bodies real rows in an isolated card catalog."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from quorune.carddb import CardDatabase, CardRecord
from quorune.util import stable_json
from scripts.build_test_database import _card_payload, build_fixture_database


class RuntimeCardFixture(CardDatabase):
    def __init__(self, path: Path):
        super().__init__(path)
        self._fixture_cards: dict[str, dict] = {}

    @classmethod
    def fork(cls, test, source: CardDatabase):
        directory = Path(test.enterContext(TemporaryDirectory()))
        path = directory / "runtime-fixture.sqlite3"
        with closing(sqlite3.connect(source.path.resolve().as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(path)) as copy:
                original.backup(copy)
        return test.enterContext(cls(path))

    def add_record(self, record: CardRecord) -> CardRecord:
        payload = _card_payload(record)
        identity = record.oracle_id
        existing = self._fixture_cards.get(identity)
        if existing is None:
            with TemporaryDirectory(dir=self.path.parent) as directory:
                fixture = Path(directory) / "card.json"
                supplement = fixture.with_suffix(".sqlite3")
                fixture.write_text(
                    stable_json({"schema_version": 1, "cards": [payload], "rulings": []}),
                    encoding="utf-8",
                )
                build_fixture_database(fixture, supplement)
                self._append_catalog(supplement, {**self._fixture_cards, identity: payload})
            self._fixture_cards[identity] = payload
        elif existing != payload:
            raise ValueError(f"Conflicting runtime fixture card {identity}")
        return self.by_oracle_id(record.oracle_id)

    def _append_catalog(self, supplement: Path, cards: dict[str, dict]) -> None:
        connection = self.connection
        connection.execute("ATTACH DATABASE ? AS generated_fixture", (str(supplement),))
        try:
            with connection:
                connection.execute("INSERT INTO cards SELECT * FROM generated_fixture.cards")
                connection.execute("INSERT INTO aliases SELECT * FROM generated_fixture.aliases")
                connection.execute(
                    "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                    ("runtime_fixture_cards_sha256", sha256(stable_json(cards).encode()).hexdigest()),
                )
        finally:
            connection.execute("DETACH DATABASE generated_fixture")
