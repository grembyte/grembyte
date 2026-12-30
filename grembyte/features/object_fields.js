// Field paths and explicit comparisons for the object inspector. Loaded with
// monitor.js. All traversal runs on a runtime thread. Never invoke a getter.
const MAX_PATH_ELEMENTS = 4096;
const MAX_COMPARE_OBJECTS = 256;
const MAX_COMPARE_FIELDS = 1000;
const MANAGED_LIST = /^System\.Collections\.Generic\.List[<`]/;

function fieldMember(node, name) {
  // A node is a typed storage location or the object at the root.
  const instance = fieldInstance(node);
  if (!instance)
    return null;
  const fields = instance.layout.fields.filter(f => !f.static && f.name === name);
  if (fields.length !== 1)
    return null;
  const field = fields[0];
  return { type: field.type, address: instance.base.add(field.offset) };
}

function fieldInstance(node) {
  if (node.layout)
    return node;
  const { address, type } = node;
  if (isStruct(type) && type.klass && !type.klass.isNull()) {
    const layout = engine.layout(type.klass);
    const header = layout.headerSize === undefined ? OBJECT_HEADER : layout.headerSize;
    return { layout, base: address.sub(header) };
  }
  let object;
  if (REFERENCE_KINDS.has(type.kind))
    object = address.readPointer();
  else if (type.engine === 'weak' || type.engine === 'interface')
    object = engine.readValue(type, address).object;
  else
    return null;
  if (!object || object.isNull())
    return null;
  const klass = engine.classOf(object);
  return klass === null ? null : { layout: engine.layout(klass), base: object };
}

function fieldArray(node) {
  // Return only live elements. Re-read the storage on every lookup, including
  // a List<T>'s logical count, which is often smaller than its capacity.
  let type, data, stride, count;
  if (node.type && node.type.engine === 'array') {
    type = node.type.element;
    data = node.address.readPointer();
    stride = node.type.elementSize;
    count = node.address.add(Process.pointerSize).readS32();
    if (count > node.address.add(Process.pointerSize + 4).readS32())
      return null;
  } else {
    let instance = fieldInstance(node);
    if (!instance || engine.id === 'unreal')
      return null;
    let size = null;
    if (instance.layout.rank === 0) {
      if (!MANAGED_LIST.test(instance.layout.name))
        return null;
      const items = fieldMember(instance, '_items');
      const length = fieldMember(instance, '_size');
      if (!items || !length || length.type.kind !== T.I4)
        return null;
      size = length.address.readS32();
      instance = fieldInstance(items);
    }
    if (!instance || instance.layout.rank !== 1)
      return null;
    data = instance.base.add(ARRAY_DATA);
    type = instance.layout.element;
    stride = instance.layout.elementSize;
    count = instance.base.add(ARRAY_LENGTH).readU32();
    if (size !== null) {
      if (size > count)
        return null;
      count = size;
    }
  }
  if (!type || data.isNull() || !(stride > 0) || count < 0 ||
      !Number.isSafeInteger(count * stride) || count * stride > 0x7fffffff)
    return null;
  return { count, at: i => ({ address: data.add(i * stride), type }) };
}

function fieldElement(node, selector) {
  const view = fieldArray(node);
  if (!view)
    return null;
  if (/^\d+$/.test(selector)) {
    const index = Number(selector);
    return index < view.count ? view.at(index) : null;
  }
  // An ID must be unique. Refuse a partial search and compare integer text
  // directly so 64-bit identifiers never pass through a JavaScript Number.
  const key = /^([^.=|\[\]]+)=(-?\d+)$/.exec(selector);
  if (!key || view.count > MAX_PATH_ELEMENTS)
    return null;
  let found = null;
  for (let i = 0; i < view.count; ++i) {
    const item = view.at(i);
    if (REFERENCE_KINDS.has(item.type.kind) && item.address.readPointer().isNull())
      continue;  // an empty slot has no key
    const id = fieldMember(item, key[1]);
    if (!id || id.type.kind < T.I1 || id.type.kind > T.U8)
      return null;
    if (readValue(id.type, id.address).text.split(' ')[0] === key[2]) {
      if (found)
        return null;
      found = item;
    }
  }
  return found;
}

function walkFields(object, className, path) {
  const klass = engine.classOf(object);
  if (klass === null || typeof path !== 'string' || path.length > 1024)
    return null;
  let node = { layout: engine.layout(klass), base: object };
  if (node.layout.name !== className)
    return null;
  const parts = path.split('.');
  if (parts.length > 32)
    return null;
  for (const part of parts) {
    const match = /^([^|\[\]=]+)((?:\[[^\[\]|]+\])*)$/.exec(part);
    if (!match)
      return null;
    node = fieldMember(node, match[1]);
    if (!node)
      return null;
    for (const selector of match[2].match(/\[[^\]]+\]/g) || []) {
      node = fieldElement(node, selector.slice(1, -1));
      if (!node)
        return null;
    }
  }
  return node;
}

function checkedField(root, target) {
  const node = walkFields(ptr(root.object), target.className, target.field);
  if (!node || !node.type || !valueTypeName(node.type) ||
      valueTypeName(node.type) !== target.valueType)
    return null;
  return { object: root.object, address: node.address.toString() };
}

function inspectFields(target) {
  // Reopen a nested inspector from its original root after a reallocation.
  const nested = !!target.fromRoot;
  if (target.fromRoot) {
    const root = target.fromRoot;
    const node = walkFields(ptr(root.object), root.className, root.field);
    const next = node && readValue(node.type, node.address).target;
    if (!next)
      throw grembyteError('error.inspector.path_gone');
    target = { ...next, compareDepth: target.compareDepth };
  }
  const result = contents(target);
  if (nested && target.compareDepth === undefined)
    result.currentTarget = target;
  if (!target.klass && !target.property && result.length === undefined) {
    const klass = engine.classOf(ptr(target.address));
    result.pathRoot = klass !== null && (engine.id !== 'il2cpp' ||
      engine.classChain(klass).some(k => engine.layout(k).name === 'UnityEngine.Object'));
  }
  if (target.compareDepth === undefined)
    return result;
  return comparisonFields(target, result, target.compareDepth);
}

function comparisonFields(target, root, depth) {
  // Breadth first so a long array cannot hide the remaining root fields.
  // Limit work, output size and recursion. Class and property distinguish
  // inline structs and containers that share their parent's address.
  const identity = item => [item.address, item.klass, item.property].join(':');
  const pending = [{ data: root, path: '', remaining: Math.min(4, depth),
                     parents: [identity(target)] }];
  const fields = [];
  let truncated = false, unread = 0, chars = 0;
  for (let i = 0; i < pending.length; ++i) {
    const current = pending[i];
    let data;
    try {
      data = current.data || contents(current.target, current.logicalLength);
    } catch (_error) {
      unread++;
      continue;
    }
    if (data.length > data.fields.length ||
        (current.logicalLength !== undefined && data.length !== current.logicalLength))
      truncated = true;
    const listSize = MANAGED_LIST.test(data.name)
      ? data.fields.find(f => f.name === '_size' && !f.static) : undefined;
    const trackable = current.trackable !== false && !/^T(Map|Set)</.test(data.name);
    for (const field of data.fields) {
      if (field.static && i !== 0)
        continue;
      const value = field.value;
      const suffix = data.length === undefined ? (current.path ? '.' : '') + field.name
        : field.name.startsWith('[') ? field.name : '[' + field.name + ']';
      const path = current.path + suffix;
      if (value.target && current.remaining > 0 && !field.static) {
        const id = identity(value.target);
        if (!current.parents.includes(id)) {
          if (pending.length < MAX_COMPARE_OBJECTS) {
            // The backing array is an implementation detail of List<T>.
            // Never compare spare slots or follow stale references in them.
            const backing = listSize && field.name === '_items';
            const size = backing ? Number(listSize.value.text) : undefined;
            if (backing && (!Number.isSafeInteger(size) || size < 0)) {
              unread++;
              continue;
            }
            pending.push({ target: value.target, path: backing && current.path ? current.path : path,
                           logicalLength: size, trackable,
                           remaining: current.remaining - (backing ? 0 : 1),
                           parents: current.parents.concat(id) });
          } else
            truncated = true;
        }
      }
      const text = value.text || '';
      if (text.startsWith('? (') || value.fullText)
        unread++;
      if (fields.length >= MAX_COMPARE_FIELDS || chars + path.length + text.length > 64000) {
        truncated = true;
        break;
      }
      chars += path.length + text.length;
      fields.push({ name: path, type: field.type, text, address: field.address, trackable,
                    valueType: field.valueType, static: field.static,
                    numeric: !!field.valueType && !(field.edit && field.edit.bool) });
    }
    if (fields.length >= MAX_COMPARE_FIELDS) {
      if (i + 1 < pending.length)
        truncated = true;
      break;
    }
  }
  return { name: root.name, address: root.address, instanceName: root.instanceName,
           fields, truncated, unread };
}
