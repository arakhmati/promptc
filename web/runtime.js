// The builder replaces the final argument with an inline engine payload.
globalThis.promptcEngine = (async function (config) {
  if (config.runtime === "python") {
    const indexURL = new URL(config.index_url, document.baseURI).href;
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = indexURL + "pyodide.js";
      script.onload = resolve;
      script.onerror = () => reject(new Error("Cannot load Pyodide from " + script.src));
      document.head.appendChild(script);
    });
    const python = await globalThis.loadPyodide({indexURL});
    python.runPython(config.source);
    const bind = (name) => {
      const invoke = python.globals.get(name);
      return (...args) => JSON.parse(invoke(JSON.stringify(args)));
    };
    return {advance: bind("pc_advance"), compute_influence: bind("pc_influence")};
  }

  const bytes = Uint8Array.from(atob(config.wasm), c => c.charCodeAt(0));
  // The engine does no I/O. C++ runtime diagnostics may reference WASI
  // descriptors, which aren't available in the page (errno BADF).
  const badFile = () => 8;
  const {instance} = await WebAssembly.instantiate(bytes, {
    wasi_snapshot_preview1: {
      fd_write: badFile, fd_close: badFile, fd_seek: badFile,
      proc_exit: code => { throw new Error("WebAssembly exited with " + code); },
    },
    env: {emscripten_notify_memory_growth() {}},
  });
  const wasm = instance.exports;
  wasm._initialize?.();

  function invoke(operation, words, ...args) {
    const address = wasm.pc_buffer(words.length);
    new Int32Array(wasm.memory.buffer, address, words.length).set(words);
    const size = operation(...args);
    // Both the vector and linear memory may move during a call.
    const output = wasm.pc_buffer(0);
    return Array.from(new Int32Array(wasm.memory.buffer, output, size));
  }

  return {
    advance(frame, orders, steps) {
      return invoke(wasm.pc_advance, frame.concat(orders), frame.length, orders.length, steps);
    },
    compute_influence(terrain, units) {
      const height = terrain.length, width = terrain[0].length;
      const data = invoke(wasm.pc_influence, terrain.flat().concat(units.flat()), height, width, units.length);
      return Array.from({length: 2}, (_, team) =>
        Array.from({length: height}, (_, row) => {
          const offset = (team * height + row) * width;
          return data.slice(offset, offset + width);
        }));
    },
  };
})(/*PROMPTC_ENGINE*/);
