rpc.exports = {
  assemblies() {
    return engine.assemblies();
  },
  typeAssemblies() {
    // Unreal also has packages with types but no functions.
    return engine.id === 'unreal' ? engine.typeAssemblies() : engine.assemblies();
  },
  typeIndex(assembly) {
    return engine.typeIndex(assembly);
  },
  classes(assembly) {
    return engine.classes(assembly);
  },
  fields(assembly) {
    // The fields each class declares, for the field catalog
    return engine.fields(assembly);
  },
  methodBodies(assembly, tokens) {
    return engine.methodBodies(assembly, tokens);
  },
  nativeSymbols() {
    // [[address, name], ...] of compiled engine code (IL2CPP, Unreal)
    return engine.nativeSymbols();
  },
  staticAreas(requests) {
    // Where classes keep their static fields (Mono), for the pointer scan
    return engine.staticAreas(requests);
  },
  resolveTokens(assembly, tokens) {
    return engine.resolveTokens(assembly, tokens);
  },
  functionCalls(assembly, tokens) {
    // The calls in Blueprint bytecode (Unreal), see the adapter's functionCalls
    return engine.functionCalls(assembly, tokens);
  }
};
