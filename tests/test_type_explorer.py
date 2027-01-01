"""Data type explorer, including live metadata from all three stand-in engines."""

from contextlib import contextmanager

from grembyte.features.catalog import TYPES, CatalogWorker, catalog_methods, csharp_name
from grembyte.features.scripts import ScriptWorker
from tests import test_grembytequest, test_il2cpp, test_mono, test_unreal
from tests.test_hooks import (  # pylint: disable=unused-import
    _Target,
    _wait_for,
    fixture_qt_app,  # noqa: F401
    requires_target,
)


@contextmanager
def _explore(qt_app, target, selection=()):
    catalog = CatalogWorker(target.pid, kind=TYPES, selection=selection)
    worker = ScriptWorker(target.pid)
    entries, answers, failed = {}, [], []
    catalog.assembly_loaded.connect(
        lambda _assembly, types: entries.update({entry["name"]: entry for entry in types}))
    catalog.catalog_failed.connect(failed.append)
    catalog.assembly_failed.connect(lambda _assembly, message: failed.append(message))
    worker.type_read.connect(lambda _request, answer: answers.append(answer))
    worker.type_failed.connect(lambda _request, message: failed.append(message))
    worker.worker_failed.connect(failed.append)

    def details(name, **changes):
        worker.type_details({**entries[name], **changes})
        _wait_for(qt_app, lambda: answers or failed)
        assert not failed, failed
        return answers.pop()

    try:
        if isinstance(target, test_grembytequest._Game):
            target.identity("GrembyteQuest", "GameState", "NewGame", 1)
        catalog.start()
        _wait_for(qt_app, catalog.isFinished, timeout=30)
        qt_app.processEvents()
        assert not failed, failed
        worker.start()
        yield entries, details
    finally:
        for thread in (catalog, worker):
            thread.requestInterruption()
            thread.wait(5000)
        target.close()


def _check_statics(entry, answer):
    instances = next(row for row in answer["fields"] if row["name"] == "Instances")
    assert instances["storage"] == "data"
    assert instances["value"] == "7"
    assert instances["address"] == answer["statics"][entry["id"]]


@requires_target
@test_grembytequest.requires_build
def test_grembytequest_types(tmp_path, qt_app):
    game = test_grembytequest._Game(tmp_path / "Player.log")
    with _explore(qt_app, game, ("Assembly-CSharp", "mscorlib")) as (entries, details):
        state = details("GrembyteQuest.GameState")
        current = next(field for field in state["fields"] if field["name"] == "Current")
        assert current["storage"] == "data" and current["address"]
        assert any(method[0] == "NewGame" for method in state["methods"])
        [nested] = [entry for name, entry in entries.items()
                    if csharp_name(name) == "GrembyteQuest.AsciiTerminal.TextRun"]
        assert nested["kind"] == "struct"
        assert details("GrembyteQuest.ViewMode")["values"]["1"] == "Character"
        assert details("System.AttributeTargets")["flags"]
        assert game.alive()


@requires_target
def test_mono_types(tmp_path, qt_app):
    target = test_mono._MonoTarget(test_mono._build(tmp_path))
    with _explore(qt_app, target) as (entries, details):
        assert len(entries) == 7 and "System.Object" not in entries
        assert entries["Game.DamageType"]["kind"] == "enum"
        enum = details("Game.DamageType")
        assert enum["base"] == "System.Int32"
        assert enum["values"] == {"0": "Physical", "1": "Fire", "2": "Frost"}
        combat = details("Game.Combat")
        assert combat["parents"][0] == {
            "id": entries["Game.Combat"]["parent"], "name": "UnityEngine.Component"}
        inherited = combat["fields"][0]
        assert inherited["name"] == "m_CachedPtr"
        assert inherited["declared"] == "UnityEngine.Object"
        _check_statics(entries["Game.Combat"], combat)
        assert details("Game.Combat", index=2) is None


@requires_target
def test_il2cpp_types(tmp_path, qt_app):
    with _explore(qt_app, _Target(test_il2cpp._build(tmp_path))) as (entries, details):
        assert entries["Game.Vec"]["kind"] == "struct"
        assert [f["name"] for f in details("Game.Vec")["fields"]] == ["x", "y", "z"]
        assert details("Game.Bag<T>")["methods"][0][0] == "Add"
        hero = details("Game.Hero")
        _check_statics(entries["Game.Hero"], hero)
        assert len(hero["methods"]) == 9
        assert details("Game.Hero", index=99) is None


@requires_target
def test_unreal_types(tmp_path, qt_app):
    with _explore(qt_app, _Target(test_unreal._build(tmp_path, "INVENTORY"))) as (entries, details):
        assert "Object" not in entries
        assert entries["Slot"]["kind"] == "struct"
        assert [f["name"] for f in details("Slot")["fields"]] == ["ItemId", "Amount"]
        assert entries["EPrimaryAttribute"]["kind"] == "enum"
        assert details("EPrimaryAttribute")["values"] == {"0": "Might", "2": "Dexterity"}
        entry = entries["BP_Hero_C"]
        assert entry["parent"] == entries["Hero"]["id"]
        bp = details("BP_Hero_C")
        assert bp["parents"][0]["id"] == entry["parent"]
        health = next(row for row in bp["fields"] if row["name"] == "Health")
        assert health["owner"] == entry["parent"] and health["offset"] == 0x70
        [method] = catalog_methods(entry["assembly"], [(entry["name"], bp["methods"])], "unreal")
        assert method.signature == "BP_Hero_C:Loot (AHero*,int32)"
        assert details("BP_Hero_C", path="/Game/Other") is None


@requires_target
def test_window_follows_types_methods_and_objects(tmp_path, qt_app):
    # pylint: disable=import-outside-toplevel,protected-access
    from types import SimpleNamespace

    from grembyte.engines.registry import engine_by_id
    from grembyte.ui.localization import load_translations
    from grembyte.ui.widgets.catalog import CatalogDialog
    from grembyte.ui.widgets.type_explorer import TypeExplorerDialog

    target = test_mono._MonoTarget(test_mono._build(tmp_path))
    worker = ScriptWorker(target.pid)
    worker.start()
    t = load_translations("de")
    engine = engine_by_id("mono")
    dialog = TypeExplorerDialog(t, target.pid, engine, SimpleNamespace(worker=lambda: worker))
    dialog.show()
    catalog = None
    try:
        _wait_for(qt_app, lambda: not dialog.busy.is_busy())
        types = dialog.types.model()
        assert types.rowCount() == 7
        dialog.search.setText("game.co*")
        _wait_for(qt_app, lambda: types.rowCount() == 1)
        dialog.types.selectRow(0)
        _wait_for(qt_app, lambda: not dialog.busy.is_busy())
        assert "Game.Combat" in dialog.header.text()
        fields = dialog.fields.model()
        assert fields.rowCount() == 3
        assert "geerbt" in fields.index(0, 3).data()
        assert fields.index(2, 5).data() == "7"
        dialog.member_filter.setText("health int32")
        assert fields.rowCount() == 1
        dialog.member_filter.clear()

        objects = []
        dialog.objects_requested.connect(objects.append)
        dialog.objects_button.click()
        assert objects == ["Game.Combat"]
        dialog.tabs.setCurrentWidget(dialog.methods)
        dialog.methods.selectRow(0)
        method = dialog.methods.model().key(0)
        catalog = CatalogDialog(t, target.pid, engine=engine)
        dialog.method_requested.connect(catalog.show_method)
        dialog.catalog_button.click()
        _wait_for(qt_app, lambda: catalog._worker is None)
        assert catalog.selected_method() == method

        dialog.framework.setChecked(True)
        _wait_for(qt_app, lambda: not dialog.busy.is_busy())
        dialog.types.selectRow(0)
        _wait_for(qt_app, lambda: not dialog.busy.is_busy())
        dialog.hierarchy.doubleClicked.emit(dialog.hierarchy.model().index(0, 0))
        _wait_for(qt_app, lambda: not dialog.busy.is_busy())
        assert dialog.current["name"] == "UnityEngine.Component"
        assert dialog.hierarchy.model().index(2, 0).data() == "Game.Combat"

        dialog.search.setText("enum")
        _wait_for(qt_app, lambda: types.rowCount() == 1)
        dialog.types.selectRow(0)
        _wait_for(qt_app, lambda: not dialog.busy.is_busy())
        assert dialog.tabs.currentWidget() is dialog.constants
        assert not dialog.objects_button.isEnabled()
        assert dialog.constants.model().index(2, 0).data() == "Frost"
        assert dialog.constants.model().index(2, 1).data() == "2"
    finally:
        if catalog:
            catalog.close()
        dialog.close()
        worker.requestInterruption()
        worker.wait(5000)
        target.close()


def test_late_answers_unloads_and_il2cpp_enum_names(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,protected-access,unused-argument
    from types import SimpleNamespace

    from grembyte.engines.registry import engine_by_id
    from grembyte.ui.localization import load_translations
    from grembyte.ui.widgets.type_explorer import TypeExplorerDialog

    # Feed the list and the responses separately so requests can finish out of order.
    monkeypatch.setattr(TypeExplorerDialog, "reload", lambda self: None)
    worker = ScriptWorker(0)
    t = load_translations("en")
    dialog = TypeExplorerDialog(t, 0, engine_by_id("il2cpp"), SimpleNamespace(worker=lambda: worker))
    try:
        dialog._loaded("Game", [
            {"name": "Hero", "kind": "class", "assembly": "Game", "id": "1", "parent": None},
            {"name": "Skill", "kind": "enum", "assembly": "Game", "id": "2", "parent": None}])
        dialog._finished()
        dialog.types.selectRow(0)
        first = dialog._pending
        dialog.types.selectRow(1)
        second = dialog._pending
        assert first != second and dialog.objects_button.isHidden()
        worker.type_read.emit(first, None)
        assert dialog.busy.is_busy() and dialog._pending == second
        worker.type_read.emit(second, {
            "methods": [], "parents": [], "statics": {}, "base": "System.Byte", "flags": True,
            "fields": [{"name": "Magic", "type": "Skill", "storage": "const", "owner": "2",
                        "declared": "Skill", "offset": 0}]})
        assert "System.Byte" in dialog.header.text() and "[Flags]" in dialog.header.text()
        assert t["types.no_values"] in dialog.header.text()
        assert dialog.constants.model().index(0, 0).data() == "Magic"
        assert dialog.constants.model().index(0, 1).data() == ""
        dialog.refresh_button.click()
        worker.type_read.emit(dialog._pending, None)
        assert dialog.header.text() == t["types.unloaded"]
        assert dialog.constants.model().rowCount() == 0
        assert dialog.refresh_button.isEnabled() and not dialog.busy.is_busy()
    finally:
        dialog.close()
