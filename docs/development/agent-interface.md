# Agent interface

<!-- Written by scripts/agent_interface.py; do not edit by hand. -->

The agents that run in the game answer Grembyte through Frida's RPC: each defines
`rpc.exports`, and Python calls an export through `script.exports_sync` in snake case
(`exports_sync.add_monitor(...)` runs `addMonitor`). This page lists, per agent, its
exports and where Python calls them, so that a change on one side finds the other.

The callers are found by name: a call `x.name(...)` or the string `"name"` (dispatch
through `getattr`), so a same-named method of another object can show up.

- *Loaded by*: the modules that create the agent.
- *Called in*: calls in those modules, and in the base classes their classes inherit
  from another module (such as `AgentWorker` in `features/trace.py`).
- *Same name elsewhere*: the same name in other modules. These are mostly the window
  calling the worker's Python method of that name, which then calls the export. Common
  names without an underscore (`stop`, `inspect`) are left out there.

Regenerate the page after changing an agent's exports:

```bash
./.venv/bin/python scripts/agent_interface.py
```


## `features/catalog.js`

Agent: [`features/catalog.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js). Loaded by: [`features/call_graph.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/call_graph.py), [`features/catalog.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py), [`features/managed_statics.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/managed_statics.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`assemblies`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L2) | `assemblies` | [`features/call_graph.py:427`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/call_graph.py#L427), [`features/catalog.py:260`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py#L260) | – |
| [`typeAssemblies`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L5) | `type_assemblies` | [`features/catalog.py:258`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py#L258) | – |
| [`typeIndex`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L9) | `type_index` | [`features/catalog.py:297`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py#L297) | – |
| [`classes`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L12) | `classes` | [`features/call_graph.py:438`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/call_graph.py#L438), [`features/catalog.py:304`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py#L304) | – |
| [`fields`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L15) | `fields` | [`features/catalog.py:28`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py#L28) (+1) | – |
| [`methodBodies`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L19) | `method_bodies` | [`features/call_graph.py:469`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/call_graph.py#L469) | – |
| [`nativeSymbols`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L22) | `native_symbols` | [`features/catalog.py:336`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.py#L336) | – |
| [`staticAreas`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L26) | `static_areas` | [`features/managed_statics.py:59`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/managed_statics.py#L59) | – |
| [`resolveTokens`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L30) | `resolve_tokens` | [`features/call_graph.py:470`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/call_graph.py#L470) | – |
| [`functionCalls`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/catalog.js#L33) | `function_calls` | [`features/call_graph.py:465`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/call_graph.py#L465) | – |

## `features/monitor.js`

Agent: [`features/monitor.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js). Loaded by: [`features/method_hooks.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py), [`features/monitor.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py), [`features/scripts.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`addMonitor`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3148) | `add_monitor` | [`features/monitor.py:368`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L368) | [`ui/widgets/method_monitor.py:382`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/method_monitor.py#L382) |
| [`removeMonitor`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3149) | `remove_monitor` | [`features/monitor.py:375`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L375) | [`ui/widgets/method_monitor.py:394`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/method_monitor.py#L394) (+1) |
| [`inspect`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3150) | `inspect` | [`features/method_hooks.py:210`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L210) (+2), [`features/monitor.py:247`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L247) (+2), [`features/scripts.py:469`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L469) (+1) | – |
| [`staticFields`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3151) | `static_fields` | [`features/method_hooks.py:249`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L249) (+2), [`features/scripts.py:597`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L597) (+1) | [`ui/widgets/catalog.py:991`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/catalog.py#L991), [`ui/widgets/code_completion.py:537`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/code_completion.py#L537) (+2), [`ui/widgets/member_lookup.py:77`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/member_lookup.py#L77) |
| [`typeDetails`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3152) | `type_details` | [`features/scripts.py:584`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L584) (+1) | [`ui/widgets/type_explorer.py:288`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/type_explorer.py#L288) |
| [`fullText`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3153) | `full_text` | [`features/method_hooks.py:412`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L412), [`features/monitor.py:418`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L418), [`features/scripts.py:758`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L758) | [`ui/widgets/inspection.py:172`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/inspection.py#L172) |
| [`evaluate`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3154) | `evaluate` | [`features/method_hooks.py:216`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L216) (+2), [`features/monitor.py:257`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L257) (+2), [`features/scripts.py:475`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L475) (+1) | – |
| [`describeCall`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3155) | `describe_call` | [`features/monitor.py:388`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L388) | [`ui/widgets/method_call.py:204`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/method_call.py#L204) (+1) |
| [`callStatic`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3156) | `call_static` | [`features/monitor.py:393`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L393) | – |
| [`callFound`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3157) | `call_found` | [`features/monitor.py:284`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L284) (+2) | [`engines/base.py:144`](https://github.com/grembyte/grembyte/blob/main/grembyte/engines/base.py#L144), [`ui/widgets/method_call.py:214`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/method_call.py#L214) |
| [`listMethods`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3158) | `list_methods` | [`features/method_hooks.py:368`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L368), [`features/monitor.py:403`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L403), [`features/scripts.py:752`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L752) | [`ui/widgets/inspection.py:125`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/inspection.py#L125) |
| [`classMembers`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3159) | `class_members` | [`features/method_hooks.py:397`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L397), [`features/scripts.py:753`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L753) | [`ui/widgets/member_lookup.py:129`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/member_lookup.py#L129) |
| [`classInfo`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3160) | `class_info` | [`features/method_hooks.py:242`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L242) (+2), [`features/scripts.py:506`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L506) (+1) | [`ui/widgets/code_completion.py:598`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/code_completion.py#L598), [`ui/widgets/member_lookup.py:66`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/member_lookup.py#L66) |
| [`classNames`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3161) | `class_names` | [`features/method_hooks.py:236`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L236) (+2), [`features/scripts.py:498`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L498) (+1) | [`ui/widgets/code_completion.py:532`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/code_completion.py#L532) (+1), [`ui/widgets/member_lookup.py:117`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/member_lookup.py#L117) |
| [`staticFieldSources`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3162) | `static_field_sources` | [`features/monitor.py:115`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L115) | – |
| [`assemblyFields`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3164) | `assembly_fields` | [`features/monitor.py:126`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L126) | – |
| [`staticMethodSources`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3165) | `static_method_sources` | [`features/monitor.py:153`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L153) | – |
| [`assemblyClasses`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3167) | `assembly_classes` | [`features/monitor.py:164`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L164) | – |
| [`describeMethod`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3168) | `describe_method` | [`features/method_hooks.py:270`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L270) (+2), [`features/monitor.py:298`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L298) (+2), [`features/scripts.py:537`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L537) (+1) | [`ui/widgets/method_call.py:229`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/method_call.py#L229) |
| [`callOn`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3169) | `call_on` | [`features/method_hooks.py:276`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L276) (+2), [`features/monitor.py:305`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L305) (+2), [`features/scripts.py:543`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L543) (+1) | [`ui/widgets/method_call.py:230`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/method_call.py#L230) |
| [`addMethodHook`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3170) | `add_method_hook` | [`features/method_hooks.py:334`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L334) | [`ui/widgets/hooks.py:964`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/hooks.py#L964) (+2) |
| [`removeMethodHook`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3171) | `remove_method_hook` | [`features/method_hooks.py:342`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L342) | – |
| [`setMethodHookEnabled`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3172) | `set_method_hook_enabled` | [`features/method_hooks.py:348`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L348) | – |
| [`setMethodHookTransform`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3176) | `set_method_hook_transform` | [`features/method_hooks.py:345`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L345) | – |
| [`setMethodHookPhase`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3182) | `set_method_hook_phase` | [`features/method_hooks.py:354`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L354) | – |
| [`setMethodHookDebug`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3191) | `set_method_hook_debug` | [`features/method_hooks.py:351`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L351) | – |
| [`gasAttributes`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3195) | `gas_attributes` | [`features/scripts.py:553`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L553) (+1) | [`ui/widgets/gas_attributes.py:255`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/gas_attributes.py#L255) |
| [`gasSetBase`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3196) | `gas_set_base` | [`features/scripts.py:560`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L560) (+1) | [`ui/widgets/gas_attributes.py:272`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/gas_attributes.py#L272) |
| [`browseClasses`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3197) | `browse_classes` | [`features/scripts.py:574`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L574) (+1) | [`ui/widgets/object_browser.py:251`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/object_browser.py#L251), [`ui/widgets/reference_graph.py:624`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/reference_graph.py#L624) |
| [`browseInstances`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3198) | `browse_instances` | [`features/scripts.py:608`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L608) (+1) | [`ui/widgets/object_browser.py:273`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/object_browser.py#L273) |
| [`resolveReferences`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3199) | `resolve_references` | [`features/scripts.py:624`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L624) (+1) | [`ui/main_window.py:3876`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/main_window.py#L3876), [`ui/widgets/owning_objects.py:191`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/owning_objects.py#L191), [`ui/widgets/reference_graph.py:523`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/reference_graph.py#L523) |
| [`locateFields`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3200) | `locate_fields` | [`features/scripts.py:639`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L639) (+1) | [`ui/main_window.py:3479`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/main_window.py#L3479) (+1) |
| [`addScript`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3201) | `add_script` | [`features/scripts.py:704`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L704) | [`cli.py:685`](https://github.com/grembyte/grembyte/blob/main/grembyte/cli.py#L685), [`ui/widgets/scripts.py:614`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/scripts.py#L614) (+5) |
| [`updateScript`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3202) | `update_script` | [`features/scripts.py:707`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L707) (+1) | [`cli.py:727`](https://github.com/grembyte/grembyte/blob/main/grembyte/cli.py#L727) (+3), [`ui/widgets/scripts.py:853`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/scripts.py#L853) (+1) |
| [`removeScript`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3203) | `remove_script` | [`features/scripts.py:710`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L710) | [`ui/widgets/gas_attributes.py:455`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/gas_attributes.py#L455), [`ui/widgets/scripts.py:892`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/scripts.py#L892) (+1) |
| [`setScriptTimings`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3204) | `set_script_timings` | [`features/scripts.py:663`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L663) (+1) | – |
| [`prewarmScripts`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3205) | `prewarm_scripts` | [`features/scripts.py:254`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L254) | – |
| [`reflectionBuild`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3207) | `reflection_build` | [`features/scripts.py:242`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L242) | – |
| [`useStoredOffsets`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3209) | `use_stored_offsets` | [`features/scripts.py:244`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L244) | – |
| [`inspectExpression`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3210) | `inspect_expression` | [`features/scripts.py:515`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L515) (+1) | [`ui/widgets/scripts.py:747`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/scripts.py#L747) |
| [`runScriptNow`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3211) | `run_script_now` | [`features/scripts.py:713`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L713) (+1) | – |
| [`scriptOptions`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3212) | `script_options` | [`features/scripts.py:761`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L761) | [`ui/widgets/script_params.py:303`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/script_params.py#L303) |
| [`dispose`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.js#L3213) | `dispose` | [`features/method_hooks.py:318`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/method_hooks.py#L318), [`features/monitor.py:352`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/monitor.py#L352), [`features/scripts.py:688`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/scripts.py#L688) | – |

## `features/native_monitor.js`

Agent: [`features/native_monitor.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.js). Loaded by: [`features/native_monitor.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`add`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.js#L378) | `add` | [`features/native_monitor.py:182`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.py#L182) (+2) | – |
| [`remove`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.js#L379) | `remove` | [`features/native_monitor.py:185`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.py#L185) (+2) | – |
| [`dispose`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_monitor.js#L380) | `dispose` | [`features/trace.py:399`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L399) | – |

## `features/native_trace.js`

Agent: [`features/native_trace.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js). Loaded by: [`features/native_trace.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`inventory`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js#L950) | `inventory` | [`features/native_trace.py:251`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.py#L251) (+3) | – |
| [`start`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js#L951) | `start` | [`features/native_trace.py:255`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.py#L255) (+4) | – |
| [`begin`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js#L952) | `begin` | [`features/trace.py:325`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L325) (+2) | – |
| [`finish`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js#L953) | `finish` | [`features/trace.py:328`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L328) (+2) | – |
| [`stop`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js#L954) | `stop` | [`features/native_trace.py:311`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.py#L311) (+1), [`features/trace.py:332`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L332) (+2) | – |
| [`dispose`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/native_trace.js#L960) | `dispose` | [`features/trace.py:399`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L399) | – |

## `features/trace.js`

Agent: [`features/trace.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js). Loaded by: [`features/trace.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`assemblies`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L394) | `assemblies` | [`features/trace.py:518`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L518) (+1) | – |
| [`classes`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L397) | `classes` | [`features/trace.py:526`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L526) | – |
| [`choose`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L400) | `choose` | [`features/trace.py:545`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L545) | – |
| [`start`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L401) | `start` | [`features/trace.py:493`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L493) (+3) | – |
| [`begin`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L402) | `begin` | [`features/trace.py:325`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L325) (+2) | – |
| [`finish`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L403) | `finish` | [`features/trace.py:328`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L328) (+2) | – |
| [`stop`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L404) | `stop` | [`features/trace.py:332`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L332) (+2) | – |
| [`dispose`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.js#L405) | `dispose` | [`features/trace.py:399`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/trace.py#L399) | – |

## `features/write_watch.js`

Agent: [`features/write_watch.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/write_watch.js). Loaded by: [`features/write_watch.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/write_watch.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`stop`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/write_watch.js#L333) | `stop` | [`features/write_watch.py:110`](https://github.com/grembyte/grembyte/blob/main/grembyte/features/write_watch.py#L110) | – |

## `hooks/engine.js`

Agent: [`hooks/engine.js`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js). Loaded by: [`hooks/engine.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| [`addHook`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2866) | `add_hook` | [`hooks/engine.py:442`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L442) | [`cli.py:685`](https://github.com/grembyte/grembyte/blob/main/grembyte/cli.py#L685), [`ui/main_window.py:2726`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/main_window.py#L2726), [`ui/widgets/hooks.py:844`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/hooks.py#L844) (+4) |
| [`removeHook`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2867) | `remove_hook` | [`hooks/engine.py:450`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L450) | [`ui/widgets/hooks.py:1826`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/hooks.py#L1826) (+1) |
| [`setTrainingPaused`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2868) | `set_training_paused` | [`hooks/engine.py:461`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L461) | – |
| [`setTransform`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2869) | `set_transform` | [`hooks/engine.py:453`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L453) | [`ui/widgets/hooks.py:1078`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/hooks.py#L1078) (+1) |
| [`setRepatch`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2883) | `set_repatch` | [`hooks/engine.py:392`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L392) (+1) | – |
| [`setProfiling`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2887) | `set_profiling` | [`hooks/engine.py:393`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L393) (+1) | – |
| [`setDebug`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2893) | `set_debug` | [`hooks/engine.py:465`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L465) | [`ui/widgets/hooks.py:1166`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/hooks.py#L1166) (+2) |
| [`setEnabled`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2904) | `set_enabled` | [`hooks/engine.py:456`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L456) | [`ui/widgets/hooks.py:1869`](https://github.com/grembyte/grembyte/blob/main/grembyte/ui/widgets/hooks.py#L1869) |
| [`dispose`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.js#L2917) | `dispose` | [`hooks/engine.py:418`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/engine.py#L418) | – |

## `hooks/syntax.py`

Agent: the agent is a string in this module. Loaded by: [`hooks/syntax.py`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/syntax.py).

| Export | Python | Called in | Same name elsewhere |
| --- | --- | --- | --- |
| `check` | `check` | [`hooks/syntax.py:104`](https://github.com/grembyte/grembyte/blob/main/grembyte/hooks/syntax.py#L104) (+3) | – |
