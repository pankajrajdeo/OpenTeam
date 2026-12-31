// One helper thread of the speech engine: it takes shares of each step until the page closes. See voice-worker.js.
onmessage = ({ data }) => {
  const { built, memory, step, top, storage } = data;
  const alone = () => {
    throw new Error('nested step');
  };
  const engine = new WebAssembly.Instance(built, {
    env: { memory, now: () => performance.now() / 1000, parallel_for: alone },
  }).exports;
  engine.__stack_pointer.value = top;
  engine.__wasm_init_tls(storage);
  postMessage('up');
  for (let seen = 0; ;) {
    for (let spin = 0; Atomics.load(step, 0) === seen; spin++) if (spin > 2000) Atomics.wait(step, 0, seen);
    seen = Atomics.load(step, 0);
    const [count, task, context] = [step[1], step[4], step[5]];
    for (let i; (i = Atomics.add(step, 2, 1)) < count;) engine.tinyasr_web_task(task, context, i);
    Atomics.add(step, 3, 1);
    Atomics.notify(step, 3);
  }
};
