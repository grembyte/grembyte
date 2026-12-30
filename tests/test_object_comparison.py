"""Inspector comparisons and tracked paths on all three stand-in engines."""

from contextlib import contextmanager

from grembyte.core.pointer import (
    PointerChain,
    field_chain,
    field_path_type,
    split_object,
)
from grembyte.features.object_comparison import compare, path_options
from tests import test_il2cpp, test_mono, test_unreal
from tests.test_hooks import _Target, _wait_for, fixture_qt_app, requires_target  # noqa: F401


@contextmanager
def _inspections(target, app, tick="tick"):
    from grembyte.features.scripts import ScriptWorker

    worker = ScriptWorker(target.pid)
    results, errors = {}, {}
    for signal in (worker.fields_located, worker.inspected):
        signal.connect(results.__setitem__)
    for signal in (worker.fields_failed, worker.inspect_failed):
        signal.connect(errors.__setitem__)

    def ask(action, arg):
        request = getattr(worker, action)(arg)
        _wait_for(app, lambda: target.send(tick, 0) and (request in results or request in errors))
        assert not errors, errors
        return results[request]

    try:
        worker.start()
        yield ask
    finally:
        worker.requestInterruption()
        worker.wait(5000)
        target.close()


@requires_target
def test_unreal_paths_follow_reallocated_slots_and_reject_duplicate_ids(tmp_path, qt_app):
    target = _Target(test_unreal._build(tmp_path, "INVENTORY"))
    with _inspections(target, qt_app) as ask:
        def find(path, kind="int32", **args):
            return ask("locate_fields", [{"className": "BP_Hero_C", "name": "BP_Hero_C_0",
                                          "field": path, "valueType": kind, **args}])[0]

        item = "Inventory[ItemId=1001].Amount"
        first = find(item)
        assert first and first == find("Inventory[1].Amount")
        assert find("Inventory[2].Amount") is None
        assert find("Inventory[-1].Amount") is None
        assert find("Inventory[ItemId=42].Amount") is None
        assert find("Inventory[1].Amount", "float") is None
        assert find("Inventory[1].Missing") is None
        assert find("Scores[1]")
        assert find("Path[1].Y", "double")
        assert find("Health[0]") is None
        root = {"address": first["object"], "compareDepth": 2}
        before = ask("inspect", root)
        assert not before["truncated"]
        assert any(f["name"] == "Inventory[1].Amount" and f["text"] == "3"
                   for f in before["fields"])
        target.send("bag", 1)
        second = find(item, hint=first["object"])
        assert second == find("Inventory[0].Amount") and second != first
        after = ask("inspect", root)
        deltas = {d.field["name"]: d.delta for d in compare(before, after) if d.changed}
        assert deltas["Inventory[0].Amount"] == -5
        sub = ask("inspect", {"address": first["address"], "fromRoot": {
            "className": "BP_Hero_C", "field": "Inventory[0]", "object": first["object"]}})
        assert sub["fields"][1]["address"] == second["address"]
        target.send("bag", 2)
        assert find(item, hint=first["object"]) is None
        assert find("Inventory[0].Amount")


@requires_target
def test_mono_array_and_list_use_logical_size(tmp_path, qt_app):
    target = test_mono._MonoTarget(test_mono._build(tmp_path, ("FAKE_LIST", "FAKE_LIVENESS_BLOCKS")))
    target.send("spawn", 0)
    with _inspections(target, qt_app) as ask:
        def find(field):
            return ask("locate_fields", [{"className": "Game.Combat", "name": "Young Wolf",
                                          "field": field, "valueType": "int32"}])[0]

        health = find("Health")
        assert health
        assert find("Items[0].Health") == health
        assert find("Items[Health=100].Health") == health
        assert find("Items[1].Health") is None
        assert find("Numbers[3]") is None
        numbers = find("Numbers[2]")
        snap = ask("inspect", {"address": health["object"], "compareDepth": 4})
        paths = {f["name"] for f in snap["fields"]}
        assert "Items[0]" in paths and "Items[1]" not in paths
        assert any(f["name"] == "Numbers[2]" and f["address"] == numbers["address"]
                   and f["text"] == "8" for f in snap["fields"])
        assert not snap["truncated"]


@requires_target
def test_il2cpp_findable_root_and_comparison(tmp_path, qt_app):
    target = _Target(test_il2cpp._build(tmp_path, "UNITY_OBJECT"))
    target.send("rename", 0)
    with _inspections(target, qt_app, "frame") as ask:
        query = {"className": "Game.Hero", "field": "Gold", "valueType": "int32"}
        result = ask("locate_fields", [query])[0]
        assert result
        root = {"address": result["object"]}
        assert ask("inspect", root)["pathRoot"]
        before = ask("inspect", dict(root, compareDepth=1))
        target.send("rename", 1)
        after = ask("inspect", dict(root, compareDepth=1))
        assert [d.field["name"] for d in compare(before, after) if d.changed] == ["Name"]
        assert ask("locate_fields", [dict(query, hint=result["object"])]) == [result]


def _snapshot(amount, key="ItemId"):
    return {"name": "Bag", "address": "0x1000", "fields": [
        {"name": "Items[1].Amount", "type": "long", "numeric": True, "text": amount,
         "address": "0x5000", "valueType": "int64"},
        {"name": f"Items[1].{key}", "type": "int", "numeric": True, "text": "300"},
        {"name": "Title", "type": "string", "numeric": False, "text": "Hero"}]}


def test_deltas_are_exact_and_paths_have_stable_keys():
    before = _snapshot("18446744073709551614")
    after = _snapshot("18446744073709551615", "OtherId")
    differences = compare(before, after)
    assert differences[0].delta == 1
    assert differences[0].matches("up", True, "1,0")
    assert not differences[0].matches("down", False, "")
    assert not differences[0].matches("all", False, "x")
    assert differences[1].after is None and differences[3].before is None
    assert differences[2].matches("unchanged", False, "")
    assert not differences[2].matches("all", True, "")
    paths = path_options("Items[1].Amount", before["fields"])
    assert paths == ["Items[1].Amount", "Items[ItemId=300].Amount"]
    chain = field_chain("Game.Bag", paths[1], "int64", "Hero|1")
    assert PointerChain.from_json(chain.to_json()) == chain
    assert field_path_type(chain.module) == "int64"
    assert split_object(chain.module) == ("Game.Bag", paths[1], "Hero|1")
    assert chain.text() == "Game.Bag.Items[ItemId=300].Amount"


def test_comparison_uses_fixed_baseline_and_hands_id_to_the_address_list(qt_app, monkeypatch):
    from PySide6.QtWidgets import QCheckBox, QDialog

    from grembyte.ui.localization import load_translations
    from grembyte.ui.widgets.code_explorer import BoundedComboBox
    from grembyte.ui.widgets.object_inspector import ObjectInspectorDialog

    requests, entries = [], []
    root = {"address": "0x1000"}
    inspector = ObjectInspectorDialog(load_translations("de"), lambda *_: None, target=root,
                                      request=lambda *args: requests.append(args), pid=10)
    inspector.address_requested.connect(entries.append)
    try:
        inspector.show_contents({**root, "name": "Bag", "pathRoot": True,
                                 "instanceName": "Bag_32", "fields": []})
        inspector.compare_button.click()
        dialog = inspector._comparison
        dialog.capture.click()
        assert requests[-1] == (dict(root, compareDepth=2), dialog)
        assert not dialog.update_button.isEnabled()
        dialog.show_contents(_snapshot("4"))
        assert dialog.update_button.isEnabled()
        dialog.update_button.click()
        dialog.show_contents(_snapshot("3"))
        assert dialog.table.item(0, 4).text() == "-1" and dialog.table.isRowHidden(1)
        dialog.mode.setCurrentIndex(dialog.mode.findData("up"))
        assert dialog.table.isRowHidden(0)
        dialog.amount.setText("2")
        dialog.update_button.click()
        dialog.show_contents(_snapshot("6"))
        assert dialog.table.item(0, 2).text() == "4" and not dialog.table.isRowHidden(0)
        dialog.numeric.setChecked(True)
        dialog.search.setText("amount")
        dialog.table.selectRow(0)
        assert dialog.track.isEnabled()

        def choose_key(window):
            choice = window.findChild(BoundedComboBox)
            choice.setCurrentIndex(1)
            match = window.findChild(QCheckBox)
            assert match.isChecked()
            match.setChecked(False)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(QDialog, "exec", choose_key)
        dialog.track.click()
        assert entries[-1]["path"] == {"className": "Bag", "name": "", "object": "0x1000",
                                       "field": "Items[ItemId=300].Amount"}
        dialog.update_button.click()
        dialog.show_contents(dict(_snapshot("8"), address="0x2000"))
        assert not dialog.update_button.isEnabled() and dialog.table.rowCount() == 0
    finally:
        inspector.close()


def test_nested_inspectors_read_from_root_and_drafts_keep_unsaved_changes(qt_app, monkeypatch):
    from grembyte.ui.localization import load_translations
    from grembyte.ui.widgets import scripts
    from tests.test_scripts import _FakeScriptWorker

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    panel = scripts.ScriptPanel(load_translations("en"))
    try:
        panel.set_process(4242)
        worker = panel.worker()
        panel.inspections.inspect({"address": "0x1000"})
        worker.inspected.emit(len(worker.requests), {
            "name": "Bag", "pathRoot": True, "address": "0x1000", "fields": [{
                "name": "Items", "type": "Item[]", "offset": 8,
                "value": {"text": "Items", "target": {"address": "0x2000"}}}]})
        panel.inspections.inspectors[0].open_row(0)
        assert worker.requests[-1][1]["fromRoot"]["field"] == "Items"
        assert worker.requests[-1][1]["fromRoot"]["object"] == "0x1000"
        panel.open_for_field("Bag.Items[0]")
        assert panel.editor.label_edit.text() == "Bag.Items[0]"
        assert panel.editor.mode_combo.currentData() == "manual"
        panel.editor.code_edit.setPlainText("return 3;")
        panel.open_for_field("Bag.Items[1]")
        assert panel.editor.code_edit.toPlainText() == "return 3;"
    finally:
        if panel.editor:
            panel.editor.mark_saved()
            panel.editor.close()
        panel.shutdown()
        panel.deleteLater()
