"""Tests for the process and hook repository."""

import json
import logging
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from grembyte.db.base import Base
from grembyte.db import models  # noqa: F401  pylint: disable=unused-import
from grembyte.db.repository.hooks import HookRepository, hook_transform
from grembyte.hooks.transforms import (
    MultiplyTransform,
    ScriptTransform,
    TemplateTransform,
    TransformDefinition,
    TransformParameter,
    example_templates,
)
from grembyte.ui.localization import load_translations


@pytest.fixture(name="repository")
def fixture_repository(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'grembyte.db'}")
    Base.metadata.create_all(engine)
    yield HookRepository(sessionmaker(bind=engine))
    engine.dispose()


def _add(repository, process_id, transform, **overrides):
    fields = {
        "label": "Gold",
        "module": "game",
        "module_offset": 0x1139,
        "instruction_bytes": "0137",
        "instruction_text": "add dword ptr [rdi], esi",
        "value_type": "int32",
        "transform": transform,
    }
    fields.update(overrides)
    return repository.add_hook(process_id, **fields)


def test_processes_are_identified_by_name_and_path(repository):
    first = repository.get_or_create_process("game", "/opt/game/game")

    assert repository.get_or_create_process("game", "/opt/game/game") == first
    assert repository.get_or_create_process("game", "/other/game") != first


def test_hooks_round_trip(repository):
    process_id = repository.get_or_create_process("game", "/opt/game/game")
    other_id = repository.get_or_create_process("other", "/opt/other")
    hook_id = _add(repository, process_id, MultiplyTransform(10))
    _add(repository, other_id, MultiplyTransform(2))

    [saved] = repository.list_hooks(process_id)

    assert saved.id == hook_id
    assert (saved.module, saved.module_offset, saved.instruction_bytes) == (
        "game", 0x1139, "0137"
    )
    assert saved.template_id is None
    assert saved.transform_name == "multiply"
    assert saved.transform_source == MultiplyTransform.source.strip()
    assert [p["name"] for p in saved.transform_parameters] == ["factor", "direction"]
    assert saved.transform_params == {"factor": 10, "direction": "increase"}
    assert hook_transform(saved).describe() == "multiply(factor=10, direction=increase)"
    assert saved.enabled
    assert (saved.caller_depth, saved.callers) == (1, [])
    assert not saved.breakpoint


def test_update_and_delete_hook(repository):
    process_id = repository.get_or_create_process("game", "/opt/game/game")
    hook_id = _add(repository, process_id, MultiplyTransform(10))

    repository.update_hook(hook_id, label="Mana", transform=ScriptTransform("ctx => 1"))
    repository.update_hook(hook_id, enabled=False)
    repository.update_hook(hook_id, callers=[[("game", 0x2000)]])
    repository.update_hook(hook_id, breakpoint=True)
    [saved] = repository.list_hooks(process_id)

    assert saved.label == "Mana"
    assert saved.transform_name == "script"
    assert saved.transform_source == "ctx => 1"
    assert saved.transform_params == {}
    assert not saved.enabled
    assert saved.callers == [[["game", 0x2000]]]
    assert saved.breakpoint

    repository.delete_hook(hook_id)
    assert repository.list_hooks(process_id) == []


def test_example_templates_are_created_once(repository):
    examples = example_templates()

    repository.ensure_templates(examples)
    repository.ensure_templates(examples)

    templates = repository.list_templates()
    assert sorted(t.name for t in templates) == [
        "Clamp", "Fixed value", "Method script", "Multiplier", "Result × factor"]
    multiply = next(t for t in templates if t.name == "Multiplier")
    assert multiply == examples["multiply"]
    assert multiply.parameters[1].choice_labels[0] == "Increases only"
    assert multiply.kind == "value"
    # Method hook examples keep their kind.
    method = next(t for t in templates if t.name == "Result × factor")
    assert method.kind == "method" and method == examples["method_multiply"]


def test_example_templates_respect_existing_names(repository):
    examples = example_templates()
    repository.save_template(TransformDefinition("Multiplier", "ctx => 1"))

    repository.ensure_templates(examples)

    templates = repository.list_templates()
    assert len(templates) == 5
    assert next(t for t in templates if t.name == "Multiplier").source == "ctx => 1"


def test_save_template_rejects_duplicate_names(repository):
    first = repository.save_template(TransformDefinition("A", "ctx => 1"))
    second = repository.save_template(TransformDefinition("B", "ctx => 2"))

    with pytest.raises(ValueError, match="already exists"):
        repository.save_template(TransformDefinition("A", "ctx => 3"), second)
    repository.save_template(TransformDefinition("A", "ctx => 4"), first)

    assert [t.source for t in repository.list_templates()] == ["ctx => 4", "ctx => 2"]


def test_hooks_keep_their_copy_of_a_template(repository):
    process_id = repository.get_or_create_process("game", "/opt/game/game")
    parameters = (TransformParameter("factor", default=2, label="Faktor"),)
    template_id = repository.save_template(
        TransformDefinition("Faktor", "ctx => ctx.new * ctx.params.factor", parameters)
    )
    [template] = repository.list_templates()
    hook_id = _add(repository, process_id, TemplateTransform(template, factor=3))

    repository.save_template(
        TransformDefinition("Faktor", "ctx => ctx.new * 2", parameters), template_id
    )
    [saved] = repository.list_hooks(process_id)
    copy = hook_transform(saved)

    assert copy.definition.template_id == template_id
    assert copy.source == "ctx => ctx.new * ctx.params.factor"
    assert copy.params == {"factor": 3}
    assert copy.definition != repository.list_templates()[0]

    repository.delete_template(template_id)
    [saved] = repository.list_hooks(process_id)
    assert saved.id == hook_id
    assert saved.template_id == template_id
    assert hook_transform(saved).source == "ctx => ctx.new * ctx.params.factor"
    # The id of the deleted template is not handed out again.
    assert repository.save_template(TransformDefinition("Neu", "ctx => 1")) != template_id


def test_addresses_with_pointer_scan(tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.core.pointer import PointerChain
    from grembyte.db.repository.addresses import (
        AddressRepository,
        SavedPointerScan,
        address_pointer,
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'addresses.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    process_id = HookRepository(sessions).get_or_create_process("game", "/opt/game")
    repository = AddressRepository(sessions)
    chain = PointerChain("game", 0x3070, (0x18, 0x40, 0x4))

    gold = repository.add_address(process_id, label="Gold", value_type="int32",
                                  address=0x5000)
    score = repository.add_address(process_id, label="Score", value_type="int32",
                                   address=0x4010, pointer=PointerChain("game", 0x10))
    repository.update_address(
        gold, label="Gold!", address=0x6000, pointer=chain, frozen=True, frozen_value="5000"
    )
    repository.save_pointer_scan(gold, SavedPointerScan([chain], 5, 0x1000, 0))
    repository.save_pointer_scan(gold, SavedPointerScan([chain, chain], 5, 0x1000, 2))

    saved_gold, saved_score = repository.list_addresses(process_id)
    assert (saved_gold.label, saved_gold.address, saved_gold.frozen, saved_gold.frozen_value) \
        == ("Gold!", 0x6000, True, "5000")
    assert address_pointer(saved_gold) == chain
    assert address_pointer(saved_score) == PointerChain("game", 0x10)
    scan = repository.get_pointer_scan(gold)
    assert (scan.chains, scan.rounds) == ([chain, chain], 2)
    assert repository.get_pointer_scan(score) is None

    repository.update_address(score, pointer=None)
    assert address_pointer(repository.list_addresses(process_id)[1]) is None
    repository.delete_address(gold)
    assert [a.label for a in repository.list_addresses(process_id)] == ["Score"]
    assert repository.get_pointer_scan(gold) is None
    engine.dispose()


def test_pointer_scans_are_kept_packed(tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.core.pointer import PointerChain
    from grembyte.db.models import PointerScan
    from grembyte.db.models.pointer_scan import pack_chains, unpack_chains
    from grembyte.db.repository.addresses import AddressRepository, SavedPointerScan

    chains = [PointerChain("GameAssembly.dll", 0x3070 + index * 8, (0x18, index, 0x4))
              for index in range(2000)]
    chains.append(PointerChain("mono:Assembly-CSharp:GameState", 0x10, ()))
    as_json = [chain.to_json() for chain in chains]
    assert unpack_chains(pack_chains(as_json)) == as_json
    # Each module is named once: far smaller than the JSON objects.
    assert len(pack_chains(as_json)) * 5 < len(json.dumps(as_json))

    engine = create_engine(f"sqlite:///{tmp_path / 'scans.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    process_id = HookRepository(sessions).get_or_create_process("game", "/opt/game")
    repository = AddressRepository(sessions)
    gold = repository.add_address(process_id, label="Gold", value_type="int32", address=0x5000)
    repository.save_pointer_scan(gold, SavedPointerScan(chains, 5, 0x1000, 1))
    with sessions() as session:
        stored = session.query(PointerScan).one()
        assert stored.chains == [] and stored.packed is not None
    assert repository.get_pointer_scan(gold).chains == chains
    engine.dispose()


def test_init_db_packs_the_pointer_scans_of_older_versions(tmp_path):
    # pylint: disable=import-outside-toplevel
    import sqlite3

    from grembyte.db.engine import init_db

    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE processes (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL);
        CREATE TABLE addresses (id INTEGER PRIMARY KEY, process_id INTEGER NOT NULL,
            label VARCHAR NOT NULL, value_type VARCHAR NOT NULL, address INTEGER NOT NULL);
        CREATE TABLE pointer_scans (id INTEGER PRIMARY KEY,
            address_id INTEGER NOT NULL UNIQUE REFERENCES addresses(id) ON DELETE CASCADE,
            max_depth INTEGER NOT NULL, max_offset INTEGER NOT NULL, chains JSON NOT NULL,
            rounds INTEGER NOT NULL, created_at DATETIME, updated_at DATETIME);
        INSERT INTO processes (name) VALUES ('game');
        INSERT INTO addresses (process_id, label, value_type, address)
            VALUES (1, 'Gold', 'int32', 20480);
    """)
    chains = [{"module": "game", "base_offset": index * 8, "offsets": [0x18, 0x40]}
              for index in range(5000)]
    connection.execute(
        "INSERT INTO pointer_scans (address_id, max_depth, max_offset, chains, rounds,"
        " updated_at) VALUES (1, 5, 4096, ?, 2, '2026-01-02 03:04:05.000000')",
        (json.dumps(chains),))
    connection.commit()
    connection.close()
    size = path.stat().st_size

    engine = create_engine(f"sqlite:///{path}")
    init_db(engine)
    init_db(engine)  # nothing left to pack
    engine.dispose()

    connection = sqlite3.connect(path)
    stored, packed, updated = connection.execute(
        "SELECT chains, packed, updated_at FROM pointer_scans").fetchone()
    connection.close()
    assert stored == "[]" and packed is not None
    assert updated == "2026-01-02 03:04:05.000000"  # when it was last filtered
    assert path.stat().st_size < size / 2  # the space is given back
    from grembyte.db.models.pointer_scan import unpack_chains  # pylint: disable=C0415
    assert unpack_chains(packed) == chains


def test_init_db_adds_new_columns_with_defaults(tmp_path):
    # pylint: disable=import-outside-toplevel
    import sqlite3

    from grembyte.db.engine import init_db

    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE processes (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL)")
    connection.execute("INSERT INTO processes (name) VALUES ('game')")
    connection.execute("CREATE TABLE game_scripts (id INTEGER PRIMARY KEY, "
                       "process_id INTEGER NOT NULL, source TEXT NOT NULL)")
    connection.execute("INSERT INTO game_scripts (process_id, source) VALUES (1, 'return 1;')")
    connection.execute("CREATE TABLE script_groups (id INTEGER PRIMARY KEY, "
                       "process_id INTEGER NOT NULL, name TEXT NOT NULL)")
    connection.execute("INSERT INTO script_groups (process_id, name) VALUES (1, 'Start')")
    connection.commit()
    connection.close()

    engine = create_engine(f"sqlite:///{path}")
    init_db(engine)
    init_db(engine)

    connection = sqlite3.connect(path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(hooks)")}
    process_columns = {row[1] for row in connection.execute("PRAGMA table_info(processes)")}
    assert "pointer" in columns
    assert "created_at" in process_columns
    assert connection.execute("SELECT name FROM processes").fetchall() == [("game",)]
    assert connection.execute(
        "SELECT source, overlay_result, overlay_duration_ms FROM game_scripts"
    ).fetchall() == [("return 1;", 0, 1800)]
    assert connection.execute(
        "SELECT name, overlay_mode, overlay_duration_ms FROM script_groups"
    ).fetchall() == [("Start", "summary", 1800)]
    connection.close()
    engine.dispose()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XDG_DATA_HOME is Linux only")
def test_default_db_path_follows_environment(monkeypatch, tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.db.engine import default_db_path

    monkeypatch.delenv("GREMBYTE_DB", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert default_db_path() == tmp_path / "grembyte" / "grembyte.db"

    monkeypatch.setenv("GREMBYTE_DB", str(tmp_path / "custom.db"))
    assert default_db_path() == tmp_path / "custom.db"


def test_legacy_db_is_copied_once(tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.db.engine import adopt_legacy_db

    legacy = tmp_path / "repo" / "grembyte.db"
    legacy.parent.mkdir()
    legacy.write_bytes(b"old")
    path = tmp_path / "data" / "grembyte.db"
    path.parent.mkdir()

    assert adopt_legacy_db(path, legacy)
    assert path.read_bytes() == b"old" and legacy.exists()

    path.write_bytes(b"new")
    assert not adopt_legacy_db(path, legacy)
    assert path.read_bytes() == b"new"
    assert not adopt_legacy_db(tmp_path / "data" / "other.db", tmp_path / "missing.db")


def test_database_inserts_and_updates_are_logged_after_commit(caplog, tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.db.models import SettingRecord

    engine = create_engine(f"sqlite:///{tmp_path / 'logged.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    with caplog.at_level(logging.INFO, logger="grembyte.db"):
        with sessions() as session:
            session.add(SettingRecord(key="refresh_interval_ms", value=100))
            session.commit()
        with sessions() as session:
            record = session.get(SettingRecord, "refresh_interval_ms")
            record.value = 200
            session.commit()

    messages = [record.getMessage() for record in caplog.records
                if record.name == "grembyte.db"]
    assert messages == [
        "database record created: settings",
        "database record updated: settings (fields: value)",
    ]
    engine.dispose()


def test_rolled_back_database_changes_are_not_logged(caplog, tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.db.models import SettingRecord

    engine = create_engine(f"sqlite:///{tmp_path / 'rollback.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    with caplog.at_level(logging.INFO, logger="grembyte.db"):
        with sessions() as session:
            session.add(SettingRecord(key="refresh_interval_ms", value=100))
            session.flush()
            session.rollback()

    assert not [record for record in caplog.records
                if record.name == "grembyte.db" and record.levelno == logging.INFO]
    engine.dispose()


def test_orm_and_bulk_deletes_are_logged_after_commit(caplog, tmp_path):
    # pylint: disable=import-outside-toplevel
    from sqlalchemy import delete

    from grembyte.db.models import SettingRecord

    engine = create_engine(f"sqlite:///{tmp_path / 'deletes.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as session:
        session.add_all([
            SettingRecord(key="orm_delete", value=True),
            SettingRecord(key="bulk_delete", value=True),
        ])
        session.commit()

    with caplog.at_level(logging.INFO, logger="grembyte.db"):
        with sessions() as session:
            session.delete(session.get(SettingRecord, "orm_delete"))
            session.commit()
        with sessions() as session:
            session.execute(delete(SettingRecord).where(
                SettingRecord.key == "bulk_delete"))
            session.commit()

    messages = [record.getMessage() for record in caplog.records
                if record.name == "grembyte.db"]
    assert messages == [
        "database record deleted: settings",
        "database records deleted: settings (count: 1)",
    ]
    engine.dispose()


def test_rolled_back_deletes_are_not_logged(caplog, tmp_path):
    # pylint: disable=import-outside-toplevel
    from sqlalchemy import delete

    from grembyte.db.models import SettingRecord

    engine = create_engine(f"sqlite:///{tmp_path / 'rollback-delete.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as session:
        session.add(SettingRecord(key="to_keep", value=True))
        session.commit()

    with caplog.at_level(logging.INFO, logger="grembyte.db"):
        with sessions() as session:
            session.execute(delete(SettingRecord).where(SettingRecord.key == "to_keep"))
            session.rollback()

    assert not [record for record in caplog.records
                if record.name == "grembyte.db" and record.levelno == logging.INFO]
    engine.dispose()


def test_vacuum_frees_the_space_of_deleted_rows(tmp_path):
    # pylint: disable=import-outside-toplevel
    from sqlalchemy import text

    from grembyte.db.engine import database_size, vacuum_db

    engine = create_engine(f"sqlite:///{tmp_path / 'grembyte.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE junk (data BLOB)"))
        connection.execute(text("INSERT INTO junk VALUES (zeroblob(2000000))"))
        connection.execute(text("DROP TABLE junk"))
    size, free = database_size(engine)
    assert free > 1_900_000

    before, after = vacuum_db(engine)
    assert before == size and after < 200_000
    assert database_size(engine)[1] == 0
    engine.dispose()


def test_german_examples_and_their_hooks_become_english(repository):
    # pylint: disable=import-outside-toplevel,protected-access
    from grembyte.db.models import Hook, HookTemplate, MethodHook
    from grembyte.hooks.transforms import GERMAN_EXAMPLE_TEXTS

    examples = example_templates()
    multiply = examples["multiply"].parameters_json()
    multiply[0]["label"] = "Faktor"
    multiply[1]["label"] = "Anwenden auf"
    multiply[1]["choices"] = [["increase", "Nur Erhöhungen"], ["decrease", "Nur Verringerungen"],
                              ["both", "Alle Änderungen"]]
    script = examples["method_script"].parameters_json()
    script[0]["label"] = "Skript"
    script[0]["default"] = GERMAN_EXAMPLE_TEXTS["method_script.code_default"][1]
    process_id = repository.get_or_create_process("game", "/opt/game/game")
    with repository._sessions() as session:
        german = HookTemplate(name="Multiplikator", source=examples["multiply"].source,
                              parameters=multiply, seed_key="multiply", description="")
        own_script = HookTemplate(name="Mein Skript", source=examples["method_script"].source,
                                  parameters=script, seed_key="method_script",
                                  description="Selbst geschrieben", kind="method")
        mine = HookTemplate(name="Multi_2", source="ctx => 1", parameters=multiply)
        session.add_all([german, own_script, mine])
        session.flush()
        session.add_all([
            Hook(process_id=process_id, label="Gold", module="game", module_offset=1,
                 instruction_bytes="01", value_type="int32", template_id=german.id,
                 transform_name="Multiplikator", transform_source=german.source,
                 transform_parameters=multiply, transform_params={"factor": 2}),
            # Its template was deleted: found by the name and the unchanged code.
            Hook(process_id=process_id, label="Clamped", module="game", module_offset=2,
                 instruction_bytes="01", value_type="int32", template_id=99,
                 transform_name="Begrenzen", transform_source=examples["clamp"].source,
                 transform_parameters=examples["clamp"].parameters_json(),
                 transform_params={}),
            MethodHook(process_id=process_id, label="DoDamage", managed={"token": 1},
                       template_id=own_script.id, transform_name="Methoden-Skript",
                       transform_source=own_script.source, transform_parameters=script,
                       transform_params={"code": "// mein Code"}),
        ])
        session.commit()

    assert repository.translate_examples() == 5
    assert repository.translate_examples() == 0
    templates = {t.name: t for t in repository.list_templates()}
    assert templates["Multiplier"].parameters == examples["multiply"].parameters
    # A name and a description the user wrote stay; the German labels go.
    assert templates["Mein Skript"].description == "Selbst geschrieben"
    assert templates["Mein Skript"].parameters == examples["method_script"].parameters
    assert templates["Multi_2"].parameters[0].label == "Faktor"
    with repository._sessions() as session:
        names = {hook.label: hook for hook in session.query(Hook)}
        assert names["Gold"].transform_name == "Multiplier"
        assert names["Gold"].transform_parameters[1]["choices"][0] == ["increase", "Increases only"]
        assert names["Clamped"].transform_name == "Clamp"
        method = session.query(MethodHook).one()
        assert method.transform_name == "Method script"
        assert method.transform_parameters[0]["label"] == "Script"
        assert method.transform_params == {"code": "// mein Code"}


def test_an_english_name_taken_by_the_user_keeps_the_german_example(repository):
    # pylint: disable=import-outside-toplevel,protected-access
    from grembyte.db.models import HookTemplate

    examples = example_templates()
    with repository._sessions() as session:
        session.add_all([
            HookTemplate(name="Multiplikator", source=examples["multiply"].source,
                         parameters=examples["multiply"].parameters_json(),
                         seed_key="multiply", description=""),
            HookTemplate(name="Multiplier", source="ctx => ctx.new * 3", parameters=[]),
        ])
        session.commit()

    repository.translate_examples()
    repository.ensure_templates(examples)
    names = {t.name: t for t in repository.list_templates()}
    assert names["Multiplier"].source == "ctx => ctx.new * 3"
    assert names["Multiplikator"].source == examples["multiply"].source
    # The other examples are created all the same.
    assert {"Fixed value", "Clamp"} <= set(names)


def test_init_db_sets_aside_a_table_of_the_first_versions(tmp_path):
    # pylint: disable=import-outside-toplevel
    import sqlite3

    from grembyte.db.engine import init_db
    from grembyte.db.repository.addresses import AddressRepository

    path = tmp_path / "first.db"
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE processes (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL);
        INSERT INTO processes (name) VALUES ('game');
        CREATE TABLE addresses (id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL,
                                label VARCHAR, address VARCHAR NOT NULL,
                                value_type VARCHAR, frozen INTEGER, last_value VARCHAR);
        INSERT INTO addresses (game_id, label, address) VALUES (1, 'Gold', '0x5000');
        CREATE TABLE pointer_scans (id INTEGER PRIMARY KEY,
                                    address_id INTEGER NOT NULL UNIQUE
                                        REFERENCES addresses (id) ON DELETE CASCADE,
                                    max_depth INTEGER NOT NULL, max_offset INTEGER NOT NULL,
                                    chains JSON NOT NULL, rounds INTEGER NOT NULL DEFAULT 0);
    """)
    connection.commit()
    connection.close()

    engine = create_engine(f"sqlite:///{path}")
    init_db(engine)
    init_db(engine)

    connection = sqlite3.connect(path)
    tables = {row[0]: row[1] for row in connection.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
    # The old rows are kept; the process keeps its id and gets a path.
    assert connection.execute("SELECT label FROM addresses_old").fetchall() == [("Gold",)]
    assert connection.execute("SELECT id, name, path FROM processes").fetchall() == [
        (1, "game", "")]
    assert "addresses_old" not in tables["pointer_scans"]
    connection.close()

    sessions = sessionmaker(bind=engine)
    repository = AddressRepository(sessions)
    gold = repository.add_address(1, label="Gold", value_type="int32", address=0x5000)
    assert [(a.label, a.address) for a in repository.list_addresses(1)] == [("Gold", 0x5000)]
    # Foreign keys are on: removing the process removes its addresses.
    with engine.begin() as db:
        db.exec_driver_sql("DELETE FROM processes WHERE id = 1")
    assert repository.list_addresses(1) == [] and gold
    engine.dispose()


def test_scripts_are_saved_changed_and_deleted_per_process(tmp_path):
    # pylint: disable=import-outside-toplevel
    from grembyte.db.repository.scripts import ScriptRepository
    from grembyte.features.scripts import (
        ScriptParam, ScriptSpec, lookups_from_json, lookups_to_json, params_from_json,
        params_to_json, spec_from_saved)

    engine = create_engine(f"sqlite:///{tmp_path / 'grembyte.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    try:
        hooks = HookRepository(sessions)
        scripts = ScriptRepository(sessions)
        game = hooks.get_or_create_process("game", "/games/game")
        other = hooks.get_or_create_process("other", "/games/other")
        heal = scripts.add_script(game, label="Heal", source="ctx.log(1);", mode="repeat",
                                  seconds=60)
        scripts.add_script(other, label="Gold", source="return 1;", mode="manual", seconds=0)

        scripts.update_script(heal, seconds=30, enabled=False)
        [saved] = scripts.list_scripts(game)
        assert (saved.label, saved.source, saved.mode, saved.seconds, saved.enabled) == (
            "Heal", "ctx.log(1);", "repeat", 30, False)
        spec = ScriptSpec(saved.source, saved.mode, saved.seconds, saved.enabled, saved.label)
        assert spec.to_agent(3) == {"id": 3, "source": "ctx.log(1);", "mode": "repeat",
                                    "seconds": 30, "enabled": False, "args": {}, "options": {},
                                    "lookups": []}
        assert saved.params is None and saved.last_args is None
        assert spec_from_saved(saved).overlay_result is False
        assert spec_from_saved(saved).overlay_duration_ms == 1800
        scripts.update_script(heal, overlay_result=True, overlay_duration_ms=3900)
        assert spec_from_saved(scripts.list_scripts(game)[0]).overlay_result is True
        scripts.update_script(heal, overlay_result=False)
        assert spec_from_saved(scripts.list_scripts(game)[0]).overlay_result is False
        assert spec_from_saved(scripts.list_scripts(game)[0]).overlay_duration_ms == 3900

        # Parameters and the values of the last run are kept as JSON; empty
        # parameters remove them.
        params = (ScriptParam("item", "Item", "choice", "ItFo_Apple", 'return ["ItFo_Apple"];'),
                  ScriptParam("count", "Anzahl", "number", "1,5"))
        scripts.update_script(heal, params=params_to_json(params),
                              last_args=json.dumps({"item": "ItFo_Apple", "count": 3}))
        [saved] = scripts.list_scripts(game)
        spec = ScriptSpec(saved.source, saved.mode, saved.seconds, saved.enabled, saved.label,
                          params_from_json(saved.params))
        assert spec.params == params and json.loads(saved.last_args)["count"] == 3
        assert spec.to_agent(3)["args"] == {"item": "ItFo_Apple", "count": 1.5}
        assert spec.to_agent(3)["options"] == {"item": 'return ["ItFo_Apple"];'}
        scripts.update_script(heal, params="")
        assert scripts.list_scripts(game)[0].params is None

        # What an Unreal script looked up is kept, handed to the agent, and
        # dropped with new code (it is learned anew); broken text gives none.
        lookups = (("class", "PlayerController"), ("object", "PlayerController", None),
                   ("objects", "BP_Hero_C"))
        scripts.update_script(heal, lookups=lookups_to_json(lookups))
        [saved] = scripts.list_scripts(game)
        assert spec_from_saved(saved).lookups == lookups
        assert spec_from_saved(saved).to_agent(3)["lookups"] == [
            ["class", "PlayerController"], ["object", "PlayerController", None],
            ["objects", "BP_Hero_C"]]
        scripts.update_script(heal, source="ctx.log(1);", enabled=True)  # same code
        assert spec_from_saved(scripts.list_scripts(game)[0]).lookups == lookups
        scripts.update_script(heal, source="ctx.log(2);")
        assert scripts.list_scripts(game)[0].lookups is None
        assert lookups_from_json("{") == () and lookups_from_json('[["class"], 3]') == ()
        copy = scripts.add_script(game, label="Copy", source="x", mode="manual", seconds=0,
                                  lookups=lookups_to_json(lookups))
        assert lookups_from_json(scripts.list_scripts(game)[1].lookups) == lookups
        scripts.delete_script(copy)

        scripts.delete_script(heal)
        assert scripts.list_scripts(game) == []
        assert [script.label for script in scripts.list_scripts(other)] == ["Gold"]
    finally:
        engine.dispose()


def test_script_spec_rejects_unknown_modes_and_busy_loops():
    # pylint: disable=import-outside-toplevel
    from grembyte.features.scripts import ScriptSpec

    with pytest.raises(ValueError):
        ScriptSpec("return 1;", "hourly", 60)
    with pytest.raises(ValueError):
        ScriptSpec("return 1;", "repeat", 0)
    with pytest.raises(ValueError):
        ScriptSpec("return 1;", "once", -1)
    assert ScriptSpec("return 1;", "once", 0).mode == "once"


def test_script_params_are_checked_and_typed():
    # pylint: disable=import-outside-toplevel
    from grembyte.features.scripts import ScriptParam, ScriptSpec, choice_matches

    for bad in (dict(name="2nd"), dict(name="a b"), dict(name="x", kind="date"),
                dict(name="x", kind="choice"), dict(name="x", kind="number", default="viel"),
                dict(name="x", kind="bool", default="vielleicht")):
        with pytest.raises(ValueError):
            ScriptParam(**bad)
    with pytest.raises(ValueError):
        ScriptSpec("return 1;", params=(ScriptParam("x"), ScriptParam("x", kind="number")))
    number = ScriptParam("count", kind="number")
    assert (number.value("20"), number.value(" 2,5 "), number.value("")) == (20, 2.5, 0)
    flag = ScriptParam("all", kind="bool", default="ja")
    assert (flag.value(flag.default), flag.value("")) == (True, False)
    choice = ScriptParam("item", kind="choice", options="return [];")
    assert choice.value("") is None and choice.value("ItFo_Apple") == "ItFo_Apple"
    # Options come back from JavaScript: 3 as 3.0, true as True
    assert choice_matches(3.0, "3") and choice_matches(True, "true")
    assert not choice_matches("ItFo_Apple", "ItFo_Pear")
