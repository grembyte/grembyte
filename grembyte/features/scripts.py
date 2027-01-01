"""Scripts: JavaScript that calls game code by time, e.g. a cheat every minute.

A script is a function body (like the ``code`` of a method script, see
``grembyte.hooks.transforms``) that runs on the game thread, where game code
may be called (``engine.onMainThread``; Unreal: the next time it enters
ProcessEvent, Mono: mono_runtime_invoke on Unity's main thread). When it
runs is its ``mode``:

``"once"``    some ``seconds`` after it is started (each time grembyte attaches)
``"repeat"``  every ``seconds``; the next run is timed when one has ended;
              its ``hotkey`` pauses and resumes it
``"manual"``  only when asked (``run_now``): by the user, or by its ``hotkey``
              while the game has the focus (see grembyte.core.hotkeys)

A game without an engine adapter (a native game with an engine of its own)
has no such entry: there the agent runs scripts when a function the game
calls every frame returns, e.g. ``SDL_PollEvent`` on its main thread (see
grembyte/features/script_native.js); the first run reports which one
(``gameThread`` of 'script-run').

The body gets one ``ctx`` object:

    ctx.find("ClassName")   a live object of that class or a subclass
                            (Unreal, Unity), e.g. ctx.find("AlabamaCheatManager");
                            Unreal: searched for once, then only checked
                            while it lives; later runs search on the
                            agent's thread before the run (see lookups)
    ctx.find("ClassName", "ObjectName")   the one of that name, e.g.
                            ctx.find("UnityEngine.GameObject", "Player(Clone)")
                            or ctx.find("BP_Hero_C", "BP_Hero_C_1"); Unreal
                            also by the name in its outer (ctx.outerName),
                            e.g. "AttributeStatsWidget.PointsAvailableTracker".
                            Class default objects and templates (a widget of
                            a Widget Blueprint's tree) are never found.
    ctx.forEach("ClassName", obj => ...)   calls the function for every object
                            ctx.find could give (until it returns false) and
                            gives how many; Unreal: reads every object anew
    ctx.outerName(obj)      Unreal: the object's name after its outer's,
                            "AttributeStatsWidget.PointsAvailableTracker" (a
                            widget's outer is the widget showing it)
    ctx.call("Namespace.Class.Method", ...args)   call a static game method
                     (also "Namespace.Class:Method", as the catalog names it)
    ctx.gas          Unreal games with the Gameplay Ability System: the
                     player's attributes. ctx.gas.get("Might") or
                     ctx.gas.get("AttributeSetCore.Might"): {base, current}
                     (null without a player); ctx.gas.setBase(name, value)
                     sets the base value through the game's own code, which
                     applies the active effects to it; ctx.gas.attributes()
                     lists the sets (see ScriptWorker.gas_attributes).
                     A set numbered anew on every load
                     ("AttributeSet_Health_2147445233") is also found
                     without the number ("AttributeSet_Health.Health");
                     ctx.gas.findSet(/^AttributeSet_Health/) gives the
                     name of the first set matching, or null
    ctx.findClass("ClassName")   Unreal: the class itself, e.g. for a
                     TSubclassOf parameter: ctx.findClass("ItFo_Potion_Health_03")
    ctx.enum("EnumName")   Unreal, Mono: the values of an enum by their names,
                     ctx.enum("ELSecondStat").E_HEALTH_POINT_MAX is 71;
                     ctx.enumName("ELSecondStat", 71) the name of a value
                     (null if it has none). Unreal: found before the run on
                     the agent's thread, as classes (see lookups)
    ctx.native       machine code, in any game: module(name?) (the executable
                     by default, also under Wine), scan(pattern, module?)
                     (the one address of "48 8B ?? 05"-style bytes; none or
                     several is an error), scanAll, rip(address, dispOffset,
                     length) (an x64 RIP-relative operand's target) and
                     fn(address, ret, args, abi?) (a NativeFunction)
    ctx.args         the values of the script's parameters by name (see below)
    ctx.lang         the app language ("de" or "en")
    ctx.log(...)     output shown in the script log
    ctx.state        per-script object that persists between runs
    ctx.runs         how often it ran before
    ctx.scriptId

Objects are the wrappers method hooks get (``.call(name, ...args)``,
``.field(name)``, fields and properties as properties, methods as functions,
e.g. ``player.GetComponentByName("CharacterStats")``, ``.name``,
``.className``); a value
the body returns is shown as its result, an object with a ``target`` the
object inspector opens (``inspect``, ``evaluate`` and ``full_text`` work as
the method monitor's). Example (Avowed)::

    const cheats = ctx.find("AlabamaCheatManager");
    cheats.call("GiveHealth", 50);

A script may have parameters (``ScriptParam``): typed in when it is run by
hand, their defaults when it runs by time. A parameter is text, a number, a
bool or a choice; a choice's ``options`` is a function body like the
script's that returns the choices (asked for when they are to be shown, on
the game thread): values or ``{label, value}``, values being strings,
numbers or bools. Example (Gothic 1 Remake)::

    return ctx.call("CheatModeHelper:GetAllItems", "").map(item => ({
        label: String(item.m_Name), value: item.className}));

and the script gives the chosen item (``ctx.findClass(ctx.args.item)``).

Scripts live in the method monitor's agent (``grembyte.features.monitor``),
in a Frida session of their own.
"""

import itertools
import json
import queue
import re
import threading
from dataclasses import dataclass, field

import frida
from PySide6.QtCore import QThread, Signal  # pylint: disable=import-error,no-name-in-module

from grembyte.core import hotkeys, logs, messages, settings
from grembyte.core import sessions
from grembyte.attach.frida_attach import CLEANUP_ERRORS, FRIDA_ERRORS, attach_session
from grembyte.features import catalog_cache
from grembyte.features.monitor import (
    build_agent_source, static_field_names, static_method_names)


MODES = ("once", "repeat", "manual")
# The modes a hotkey works for: it runs a manual script, pauses and resumes a repeating one
HOTKEY_MODES = ("manual", "repeat")
# A repeating script runs at most this often
MIN_REPEAT_SECONDS = 0.1
MIN_OVERLAY_MS = 100
MAX_OVERLAY_MS = 60_000
# What a parameter's value is
PARAM_KINDS = ("text", "number", "bool", "choice")
_PARAM_NAME = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
_TRUE = {"true", "1", "ja", "yes", "wahr"}
_FALSE = {"false", "0", "nein", "no", "falsch", ""}


@dataclass(frozen=True)
class ScriptParam:
    """A parameter of a script: ``ctx.args.<name>``.

    ``default`` is the value as typed in (a choice's: its value as text, or
    empty for none); ``options`` the function body that gives a choice's
    choices (see the module's docstring).
    """

    name: str
    label: str = ""
    kind: str = "text"
    default: str = ""
    options: str = ""

    def __post_init__(self):
        if not _PARAM_NAME.match(self.name):
            raise messages.LocalizedValueError("error.scripts.param_name", name=self.name)
        if self.kind not in PARAM_KINDS:
            raise messages.LocalizedValueError("error.scripts.param_kind",
                                              kinds=", ".join(PARAM_KINDS))
        if self.kind == "choice" and not self.options.strip():
            raise messages.LocalizedValueError("error.scripts.param_options", name=self.name)
        self.value(self.default)  # a default that is no value of its kind

    def value(self, text):
        """The value of ``text`` typed in for this parameter (not a choice's:
        its value is the chosen option's); raises LocalizedValueError."""
        if self.kind == "number":
            cleaned = text.strip().replace(",", ".")
            if cleaned == "":
                return 0
            try:
                return int(cleaned)
            except ValueError:
                pass
            try:
                return float(cleaned)
            except ValueError:
                raise messages.LocalizedValueError("error.scripts.param_number",
                                                  name=self.name, text=text) from None
        if self.kind == "bool":
            word = text.strip().lower()
            if word in _TRUE:
                return True
            if word in _FALSE:
                return False
            raise messages.LocalizedValueError("error.scripts.param_bool",
                                              name=self.name, text=text)
        if self.kind == "choice":
            return text if text != "" else None
        return text

    def to_json(self):
        return {"name": self.name, "label": self.label, "kind": self.kind,
                "default": self.default, "options": self.options}

    @classmethod
    def from_json(cls, data):
        return cls(str(data["name"]), str(data.get("label", "")), str(data.get("kind", "text")),
                   str(data.get("default", "")), str(data.get("options", "")))


def params_to_json(params):
    """The parameters as the database keeps them: JSON text, or None without any."""
    return json.dumps([param.to_json() for param in params]) if params else None


def params_from_json(text):
    """The parameters of a saved script (see params_to_json)."""
    return tuple(ScriptParam.from_json(data) for data in json.loads(text)) if text else ()


def lookups_to_json(lookups):
    """The lookups an Unreal script learned (see ScriptSpec.lookups) as the
    database keeps them: JSON text, or None without any."""
    return json.dumps([list(lookup) for lookup in lookups]) if lookups else None


def lookups_from_json(text):
    """The lookups of a saved script (see lookups_to_json); broken text gives none,
    since they are only learned and found again."""
    try:
        data = json.loads(text) if text else []
    except ValueError:
        return ()
    if not isinstance(data, list):
        return ()
    return tuple(tuple(lookup) for lookup in data
                 if isinstance(lookup, list) and len(lookup) >= 2
                 and all(item is None or isinstance(item, str) for item in lookup))


def choice_matches(value, text):
    """Whether a choice's option ``value`` is the one saved as ``text``."""
    if isinstance(value, bool):
        return str(value).lower() == text.lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value)) == text
    return str(value) == text


def _hand_in_offsets(api):
    """Give the agent the Unreal offsets kept for this game build (setting
    ``script_offset_cache``): it checks and uses them instead of searching,
    and reports what it found otherwise (``unreal-offsets``, _store_offsets).
    The first script run of an Unreal game spends seconds on that search."""
    try:
        build = api.reflection_build()
        if build:
            api.use_stored_offsets(catalog_cache.load("unreal", build["module"], build["build"],
                                                      kind=catalog_cache.OFFSETS))
    except frida.RPCException as error:
        logs.log.warning("Unreal offsets not handed in: %s", messages.describe(error))


def _prewarm(api):
    """Let the agent find what Unreal scripts need now, not on the first run
    (setting ``script_prewarm``); queued commands wait meanwhile."""
    try:
        api.prewarm_scripts()
    except frida.RPCException as error:
        logs.log.warning("Unreal not prepared for scripts: %s", messages.describe(error))


def _store_offsets(payload):
    if payload.get("module") and payload.get("build") and isinstance(payload.get("offsets"), dict):
        catalog_cache.store("unreal", payload["module"], payload["build"], payload["offsets"],
                            kind=catalog_cache.OFFSETS)


@dataclass
class ScriptSpec:
    """The code of a script and when it runs (see the module's docstring).

    ``hotkey`` runs a manual script with its parameters' defaults, or pauses
    and resumes a repeating one (``Ctrl+Shift+G``, see grembyte.core.hotkeys;
    "" for none; a script that runs once has none). With ``overlay_result``
    the hotkey overlay shows a manual script's returned string when available.

    ``lookups`` are the classes and objects an Unreal script looked up in
    earlier runs (``("class", name)``, ``("object", class, name or None)``,
    ``("objects", class)``): the agent finds them before a run on its own
    thread, so the game thread need not search the object table (see
    prepareLookups in the Unreal agent). The agent learns them by itself
    (``lookups_learned``); Grembyte keeps them with the saved script.
    """

    source: str
    mode: str = "manual"
    seconds: float = 0.0
    enabled: bool = True
    label: str = ""
    params: tuple = field(default_factory=tuple)
    hotkey: str = ""
    lookups: tuple = field(default_factory=tuple)
    overlay_result: bool = False
    overlay_duration_ms: int = settings.DEFAULT_OVERLAY_MS

    def __post_init__(self):
        if self.mode not in MODES:
            raise messages.LocalizedValueError("error.scripts.mode", modes=", ".join(MODES))
        if self.seconds < 0:
            raise messages.LocalizedValueError("error.scripts.negative_seconds")
        if self.mode == "repeat" and self.seconds < MIN_REPEAT_SECONDS:
            raise messages.LocalizedValueError("error.scripts.repeat_minimum",
                                              seconds=MIN_REPEAT_SECONDS)
        # A bad duration from an import must not prevent the script from running.
        if (not isinstance(self.overlay_duration_ms, int)
                or not MIN_OVERLAY_MS <= self.overlay_duration_ms <= MAX_OVERLAY_MS):
            self.overlay_duration_ms = settings.DEFAULT_OVERLAY_MS
        self.params = tuple(self.params)
        self.lookups = tuple(tuple(lookup) for lookup in self.lookups)
        self.hotkey = (hotkeys.normalized(self.hotkey) if self.mode in HOTKEY_MODES else "")
        names = [param.name for param in self.params]
        for name in names:
            if names.count(name) > 1:
                raise messages.LocalizedValueError("error.scripts.param_twice", name=name)

    def default_args(self):
        """``ctx.args`` of a run without asking: each parameter's default."""
        return {param.name: param.value(param.default) for param in self.params}

    def to_agent(self, script_id):
        return {
            "id": script_id,
            "source": self.source,
            "mode": self.mode,
            "seconds": self.seconds,
            "enabled": self.enabled,
            "args": self.default_args(),
            "options": {param.name: param.options for param in self.params
                        if param.kind == "choice"},
            "lookups": [list(lookup) for lookup in self.lookups],
        }


def spec_from_saved(saved):
    """The ScriptSpec of a saved script (a GameScript row); raises ValueError,
    KeyError or TypeError for one that is broken."""
    return ScriptSpec(saved.source, saved.mode, saved.seconds, saved.enabled, saved.label,
                      params_from_json(saved.params), saved.hotkey or "",
                      lookups_from_json(saved.lookups), overlay_result=saved.overlay_result,
                      overlay_duration_ms=saved.overlay_duration_ms)


def _browse_options(filter_text, internal):
    """The object browser's options for the agent; ``maxObjects`` is how many
    objects Mono's liveness calculation keeps (the setting object_browser_limit)."""
    return {"filter": filter_text, "internal": bool(internal),
            "maxObjects": settings.get("object_browser_limit")}


def _reference_options(framework):
    """The reference graph's options for the agent (Mono reads the objects
    as the object browser does)."""
    return {"maxObjects": settings.get("object_browser_limit"),
            "framework": list(framework)}


class ScriptWorker(QThread):
    """Keep a Frida session open and run the scripts of one process.

    The public methods are safe to call from the GUI thread; results come
    back through the signals.
    """

    script_added = Signal(int)
    script_updated = Signal(int)
    script_removed = Signal(int)
    # script id, error text (compiling it, or a command failed)
    script_failed = Signal(int, str)
    # script id, {time, runs, result, resultIsString?, target?, logs, error}
    script_ran = Signal(int, object)
    # Request id and error or None. Scheduled runs never complete a group step.
    group_step_finished = Signal(int, object)
    # script id, all its lookups (lists) after a run added some (see ScriptSpec.lookups)
    lookups_learned = Signal(int, object)
    # As MethodMonitorWorker's, for the object inspector (see grembyte.ui.widgets.inspection)
    inspected = Signal(int, object)
    inspect_failed = Signal(int, str)
    evaluated = Signal(int, object)
    # What an expression of the code gives (Ctrl+click, see inspect_expression)
    expression_inspected = Signal(int, object)
    expression_failed = Signal(int, str)
    evaluate_failed = Signal(int, str)
    methods_listed = Signal(int, object)
    methods_failed = Signal(int, str)
    # request id, a class's members or None (see class_members)
    members_read = Signal(int, object)
    members_failed = Signal(int, str)
    # request id, the names of the classes ctx.find finds (see class_names)
    names_read = Signal(int, object)
    names_failed = Signal(int, str)
    # request id, a class's base classes and objects or None (see class_info)
    info_read = Signal(int, object)
    info_failed = Signal(int, str)
    call_described = Signal(int, object)
    called = Signal(int, object)
    call_failed = Signal(int, str)
    text_fetched = Signal(int, object)
    text_failed = Signal(int, str)
    # request id, the player's GAS attributes (see gas_attributes) or None
    gas_listed = Signal(int, object)
    gas_failed = Signal(int, str)
    # request id, {base, current} after setting a base value
    gas_set = Signal(int, object)
    gas_set_failed = Signal(int, str)
    # request id, the classes with live objects (see browse_classes)
    classes_browsed = Signal(int, object)
    browse_failed = Signal(int, str)
    # request id, the static fields of one class (see static_fields)
    statics_read = Signal(int, object)
    statics_failed = Signal(int, str)
    type_read = Signal(int, object)
    type_failed = Signal(int, str)
    # request id, the objects of one class (see browse_instances)
    instances_browsed = Signal(int, object)
    instances_failed = Signal(int, str)
    # request id, what holds each location (see resolve_references)
    references_resolved = Signal(int, object)
    references_failed = Signal(int, str)
    # request id, where each field target is (see locate_fields)
    fields_located = Signal(int, object)
    fields_failed = Signal(int, str)
    # request id, a choice parameter's options [{label, value}] (see script_options)
    options_listed = Signal(int, object)
    options_failed = Signal(int, str)
    agent_log = Signal(str, str)
    worker_failed = Signal(str)

    _ids = itertools.count(1)
    _requests = itertools.count(1)

    def __init__(self, pid, parent=None, language="en"):
        super().__init__(parent)
        self.pid = pid
        self.language = language
        self._commands = queue.Queue()
        self._ready = threading.Event()
        self._agent_error = None
        self._detach_reason = None

    def add_script(self, spec):
        """Queue a ScriptSpec and return its script id."""
        script_id = next(self._ids)
        self._commands.put(("add", script_id, spec))
        return script_id

    def update_script(self, script_id, spec):
        self._commands.put(("update", script_id, spec))

    def remove_script(self, script_id):
        self._commands.put(("remove", script_id, None))

    def run_now(self, script_id, args=None):
        """Run a script now; ``args`` are its ``ctx.args`` (else the defaults)."""
        self._commands.put(("run", script_id, args))

    def group_step(self, script_id, update=None):
        """Run with defaults or update the schedule. Return the group step request id."""
        request = next(self._requests)
        self._commands.put(("group", script_id, (request, update)))
        return request

    def script_options(self, script_id, name):
        """The options of the choice parameter ``name``, from its code on the
        game thread; expect options_listed or options_failed."""
        request_id = next(self._requests)
        self._commands.put(("options", request_id, (script_id, name)))
        return request_id

    def inspect(self, target):
        """Read an object (a result's ``target``); expect inspected or inspect_failed."""
        request_id = next(self._requests)
        self._commands.put(("inspect", request_id, target))
        return request_id

    def evaluate(self, target, names):
        """Call the named getters of an object on the game's main thread."""
        request_id = next(self._requests)
        self._commands.put(("evaluate", request_id, (target, list(names))))
        return request_id

    def list_methods(self, target):
        """List the instance methods of an object (see MethodMonitorWorker)."""
        request_id = next(self._requests)
        self._commands.put(("methods", request_id, target))
        return request_id

    def class_members(self, class_name):
        """Read the fields, properties and methods of a class, inherited ones
        too, for the completion of code; expect members_read (None: no such
        class) or members_failed. Metadata only, no game code runs."""
        request_id = next(self._requests)
        self._commands.put(("members", request_id, class_name))
        return request_id

    def class_names(self):
        """Read the names of the classes ctx.find and ctx.forEach can find
        (Unity: those deriving from UnityEngine.Object; Unreal: those with
        live objects), for the completion of code; expect names_read or
        names_failed. Metadata and the object table only."""
        request_id = next(self._requests)
        self._commands.put(("class_names", request_id, ()))
        return request_id

    def class_info(self, class_name):
        """Read what a tooltip shows of the class ctx.find looks up by
        ``class_name``: its base classes and (Unreal) its live objects; expect
        info_read (None: no such class) or info_failed."""
        request_id = next(self._requests)
        self._commands.put(("class_info", request_id, class_name))
        return request_id

    def inspect_expression(self, expression):
        """Evaluate a lookup of a script's code on the game thread, e.g.
        ``ctx.find("Health", "Eder").m_stats`` (Ctrl+click in the editor, see
        code_completion.inspect_link); expect expression_inspected with
        ``{text, target?}`` as a script's result, or expression_failed."""
        request_id = next(self._requests)
        self._commands.put(("inspect_expression", request_id, expression))
        return request_id

    def static_field_names(self):
        """Read the static fields ctx.static can read (see
        grembyte.features.monitor.static_field_names); expect names_read or
        names_failed."""
        request_id = next(self._requests)
        self._commands.put(("static_names", request_id, None))
        return request_id

    def static_method_names(self):
        """Read the static methods ctx.call can call, for the completion of
        code (see grembyte.features.monitor.static_method_names); expect
        names_read or names_failed."""
        request_id = next(self._requests)
        self._commands.put(("method_names", request_id, None))
        return request_id

    def describe_method(self, method):
        """Read the parameters of an instance method (see MethodMonitorWorker)."""
        request_id = next(self._requests)
        self._commands.put(("describe_method", request_id, method))
        return request_id

    def call_on(self, target, method, arguments):
        """Call an instance method on an object (see MethodMonitorWorker)."""
        request_id = next(self._requests)
        self._commands.put(("call_on", request_id, (target, method, list(arguments))))
        return request_id

    def gas_attributes(self):
        """Read the player's GAS attribute sets (Unreal); expect gas_listed or gas_failed.

        The answer is ``{owner, setter, component, sets: [{name, className,
        attributes: [{name, base, current}]}]}``, or None without a player.
        """
        request_id = next(self._requests)
        self._commands.put(("gas_attributes", request_id, ()))
        return request_id

    def gas_set_base(self, name, value):
        """Set the base value of the player's attribute ``name`` ("Set.Attribute")
        through the game; expect gas_set or gas_set_failed."""
        request_id = next(self._requests)
        self._commands.put(("gas_set_base", request_id, (name, float(value))))
        return request_id

    def browse_classes(self, filter_text="", internal=False):
        """List the classes with live objects (object browser); expect
        classes_browsed or browse_failed.

        The answer is ``{objects, classes: [{klass, name, cppName, package,
        count, role, matched}]}``: ``count`` objects of exactly that class,
        ``matched`` of them named with all words of ``filter_text``; ``role``
        the engine class that makes it a singleton, or None. ``internal`` also
        counts class default objects, templates and reflection objects.
        """
        request_id = next(self._requests)
        self._commands.put(("browse_classes", request_id, _browse_options(filter_text, internal)))
        return request_id

    def type_details(self, entry):
        """Read a type's hierarchy, fields, static values and declared methods.

        The entry comes from CatalogWorker's live type index. A None answer
        means the game has unloaded the type in the meantime.
        """
        request_id = next(self._requests)
        self._commands.put(("type_details", request_id, entry))
        return request_id

    def static_fields(self, class_name):
        """Read the static fields ``class_name`` declares (Mono, IL2CPP; the
        field catalog); expect statics_read or statics_failed.

        The answer is ``[{name, type, storage, value, address, valueType,
        edit}]``, as an object's fields in ``inspect``: ``address`` and
        ``edit`` only for fields kept in the class's static data
        (``storage`` 'data'), not for constants and thread statics.
        """
        request_id = next(self._requests)
        self._commands.put(("static_fields", request_id, class_name))
        return request_id

    def browse_instances(self, klass, filter_text="", internal=False):
        """List the live objects of class ``klass`` (an address as browse_classes
        gives it); expect instances_browsed or instances_failed.

        The answer is ``{instances: [{address, name, outer}], count,
        truncated}``, with ``filter_text`` only the objects named so.
        """
        request_id = next(self._requests)
        self._commands.put(("browse_instances", request_id,
                            (klass, _browse_options(filter_text, internal))))
        return request_id

    def resolve_references(self, locations, framework=()):
        """Name what holds each of ``locations`` (addresses holding a pointer
        to an object, see grembyte.features.object_references); expect
        references_resolved or references_failed.

        The answer has one entry per location, in their order: ``{location,
        kind, object, klass, className, name, field, size}`` (see the engine
        adapters' ``locateReferences``). ``framework`` are the prefixes of the
        assemblies that are not the game's (the adapter's framework_prefixes):
        Mono looks for static fields in the classes of the others.
        """
        request_id = next(self._requests)
        self._commands.put(("resolve_references", request_id,
                            ([hex(location) for location in locations],
                             _reference_options(framework))))
        return request_id

    def locate_fields(self, targets):
        """Find the field targets of the address list again (see
        grembyte.core.pointer, object bases); expect fields_located or fields_failed.

        ``targets`` are ``[{className, field, name, hint}]``, ``hint`` the
        object found last (hex text) or None. The answer has one entry per
        target, in their order: ``{address, object}`` (hex texts) or None.
        Including ``valueType`` requests a checked path with a numeric leaf.
        """
        request_id = next(self._requests)
        self._commands.put(("locate_fields", request_id,
                            (list(targets), _reference_options(()))))
        return request_id

    def full_text(self, text_id):
        """Fetch the whole text of a long string value (its ``fullText``)."""
        request_id = next(self._requests)
        self._commands.put(("text", request_id, text_id))
        return request_id

    @sessions.tracked(sessions.SCRIPTS)
    def run(self):
        session = None
        script = None
        try:
            session = attach_session(self.pid)
            sessions.SESSIONS.set_frida_session(self, session)
            session.on("detached", self._on_detached)
            script = session.create_script(build_agent_source(self.language))
            script.on("message", self._on_message)
            script.set_log_handler(self._on_log)
            script.load()
            if not self._ready.wait(5):
                raise messages.LocalizedRuntimeError("error.scripts.load_timeout")
            script.exports_sync.set_script_timings(settings.get("script_timings"))
            if settings.get("script_offset_cache"):
                _hand_in_offsets(script.exports_sync)
            if settings.get("script_prewarm"):
                _prewarm(script.exports_sync)
            settings.subscribe(self._on_settings_changed)
            while (not self.isInterruptionRequested() and self._detach_reason is None
                   and self._agent_error is None):
                try:
                    command = self._commands.get(timeout=0.05)
                except queue.Empty:
                    continue
                self._execute(script.exports_sync, *command)
            if self._agent_error and not self.isInterruptionRequested():
                raise RuntimeError(self._agent_error)
            if self._detach_reason and not self.isInterruptionRequested():
                raise messages.LocalizedRuntimeError("error.agent.detached",
                                                     reason=self._detach_reason)
        except FRIDA_ERRORS + (OSError, RuntimeError) as error:
            if not self.isInterruptionRequested():
                self.worker_failed.emit(messages.describe(error))
        finally:
            settings.unsubscribe(self._on_settings_changed)
            if script is not None:
                try:
                    script.exports_sync.dispose()
                except CLEANUP_ERRORS as error:
                    logs.cleanup_failed(error)
                try:
                    script.unload()
                except CLEANUP_ERRORS as error:
                    logs.cleanup_failed(error)
            if session is not None:
                try:
                    session.detach()
                except CLEANUP_ERRORS as error:
                    logs.cleanup_failed(error)

    def _execute(self, api, action, script_id, argument):
        try:
            if action == "add":
                api.add_script(argument.to_agent(script_id))
                self.script_added.emit(script_id)
            elif action == "update":
                api.update_script(script_id, argument.to_agent(script_id))
                self.script_updated.emit(script_id)
            elif action == "remove":
                if api.remove_script(script_id):
                    self.script_removed.emit(script_id)
            elif action == "run":
                api.run_script_now(script_id, argument)
            elif action == "group":
                request, update = argument
                if update is not None:
                    api.update_script(script_id, update.to_agent(script_id))
                    self.group_step_finished.emit(request, None)
                elif not api.run_script_now(script_id, None, request):
                    self.group_step_finished.emit(request, messages.text("scripts.group_busy"))
            elif action == "timings":
                api.set_script_timings(argument)
            elif action == "static_names":
                try:
                    self.names_read.emit(script_id, static_field_names(api))
                except (frida.RPCException, OSError) as error:
                    self.names_failed.emit(script_id, messages.describe(error))
            elif action == "method_names":
                try:
                    self.names_read.emit(script_id, static_method_names(api))
                except (frida.RPCException, OSError) as error:
                    self.names_failed.emit(script_id, messages.describe(error))
            elif action in self._REQUESTS:
                self._answer(api, action, script_id, argument)
                return
        except frida.RPCException as error:
            if action == "group":
                self.group_step_finished.emit(argument[0], messages.describe(error))
            else:
                self.script_failed.emit(script_id, messages.describe(error))

    def _on_settings_changed(self, changed):
        if "script_timings" in changed:
            self._commands.put(("timings", 0, changed["script_timings"]))

    # request action -> (agent call, answer signal, failure signal)
    _REQUESTS = {
        "inspect": ("inspect", "inspected", "inspect_failed"),
        "evaluate": ("evaluate", "evaluated", "evaluate_failed"),
        "inspect_expression": ("inspect_expression", "expression_inspected",
                               "expression_failed"),
        "methods": ("list_methods", "methods_listed", "methods_failed"),
        "members": ("class_members", "members_read", "members_failed"),
        "class_names": ("class_names", "names_read", "names_failed"),
        "class_info": ("class_info", "info_read", "info_failed"),
        "describe_method": ("describe_method", "call_described", "call_failed"),
        "call_on": ("call_on", "called", "call_failed"),
        "text": ("full_text", "text_fetched", "text_failed"),
        "gas_attributes": ("gas_attributes", "gas_listed", "gas_failed"),
        "gas_set_base": ("gas_set_base", "gas_set", "gas_set_failed"),
        "options": ("script_options", "options_listed", "options_failed"),
        "browse_classes": ("browse_classes", "classes_browsed", "browse_failed"),
        "browse_instances": ("browse_instances", "instances_browsed", "instances_failed"),
        "static_fields": ("static_fields", "statics_read", "statics_failed"),
        "type_details": ("type_details", "type_read", "type_failed"),
        "resolve_references": ("resolve_references", "references_resolved",
                               "references_failed"),
        "locate_fields": ("locate_fields", "fields_located", "fields_failed"),
    }

    def _answer(self, api, action, request_id, argument):
        call, answered, failed = self._REQUESTS[action]
        # Requests with several arguments queue them as a tuple
        arguments = argument if isinstance(argument, tuple) else (argument,)
        try:
            getattr(self, answered).emit(request_id, getattr(api, call)(*arguments))
        except frida.RPCException as error:
            getattr(self, failed).emit(request_id, messages.describe(error))

    def _on_message(self, message, _data):
        if message.get("type") == "error":
            self._agent_error = messages.describe(
                message.get("stack", messages.text("error.scripts.agent_failed")))
            self._ready.set()
            return
        payload = message.get("payload", {})
        kind = payload.get("kind")
        if kind == "ready":
            self._ready.set()
        elif kind == "script-run":
            self.script_ran.emit(payload.get("scriptId", 0), payload)
            if isinstance(payload.get("lookups"), list):
                self.lookups_learned.emit(payload.get("scriptId", 0), payload["lookups"])
            if payload.get("groupRequest") is not None:
                self.group_step_finished.emit(payload["groupRequest"], payload.get("error"))
        elif kind == "unreal-offsets":
            _store_offsets(payload)

    def _on_log(self, level, text):
        logs.agent_log("script agent", level, text)
        self.agent_log.emit(level, text)

    def _on_detached(self, reason, _crash):
        self._detach_reason = reason
