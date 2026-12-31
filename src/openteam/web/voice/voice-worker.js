// The speech engine, away from the page. TinyASR (github.com/dkaraush/tinyasr, Apache-2.0) does the work; this file
// loads it, hands it sound and passes on what it hears. Messages in: init, start, audio, stop, drop. Out: ready, heard, done, error.
let engine,
  memory,
  model,
  session = 0;
let helpers = 0,
  step,
  runTask;

const bytes = () => new Uint8Array(memory.buffer);
function read(at) {
  if (!at) return '';
  const all = bytes();
  let end = at;
  while (all[end]) end++;
  return new TextDecoder().decode(all.slice(at, end));
}
function put(data) {
  const at = engine.tinyasr_alloc(data.length);
  bytes().set(data, at);
  return [at, data.length];
}
const free = ([at, size]) => engine.tinyasr_dealloc(at, size);
const now = () => performance.now() / 1000;

// One step of the model, shared out among the helper threads. They count themselves out in step[3].
function share(count, task, context) {
  step[1] = count;
  step[4] = task;
  step[5] = context;
  Atomics.store(step, 2, 0);
  Atomics.store(step, 3, 0);
  Atomics.add(step, 0, 1);
  Atomics.notify(step, 0);
  for (let i; (i = Atomics.add(step, 2, 1)) < count;) runTask(task, context, i);
  for (let spin = 0, out; (out = Atomics.load(step, 3)) < helpers; spin++)
    if (spin > 2000) Atomics.wait(step, 3, out, 1);
}

async function threaded(code, count) {
  memory = new WebAssembly.Memory({ initial: 1024, maximum: 16384, shared: true });
  step = new Int32Array(new SharedArrayBuffer(64));
  const built = new WebAssembly.Module(code);
  engine = new WebAssembly.Instance(built, { env: { memory, now, parallel_for: share } }).exports;
  runTask = engine.tinyasr_web_task;
  const stack = 1 << 20;
  const started = [];
  try {
    await Promise.all(
      Array.from(
        { length: count - 1 },
        () =>
          new Promise((resolve, reject) => {
            const helper = new Worker('/voice/voice-helper.js');
            started.push(helper);
            helper.onmessage = resolve;
            helper.onerror = reject;
            setTimeout(reject, 10000, new Error('A helper thread did not start.'));
            helper.postMessage({
              built,
              memory,
              step,
              top: engine.tinyasr_alloc(stack) + stack,
              storage: engine.tinyasr_alloc(engine.__tls_size.value),
            });
          }),
      ),
    );
  } catch (error) {
    for (const helper of started) helper.terminate();
    throw error;
  }
  helpers = count - 1;
}

function single(code) {
  helpers = 0;
  engine = new WebAssembly.Instance(new WebAssembly.Module(code), { env: { now } }).exports;
  memory = engine.memory;
}

function load(pack, silence) {
  const [a, v, why] = [put(pack), put(silence), engine.tinyasr_alloc(256)];
  model = engine.tinyasr_load(a[0], a[1], v[0], v[1], why, 256);
  const reason = read(why);
  free(a);
  free(v);
  free([why, 256]);
  if (!model) throw new Error(reason || 'The speech model could not be read.');
  if (helpers) engine.tinyasr_set_parallel_for(model, engine.tinyasr_web_parallel_for(), 0, helpers + 1);
}

function begin(language) {
  drop();
  const [code, why] = [put(new TextEncoder().encode(`${language}\0`)), engine.tinyasr_alloc(512)];
  bytes()[why] = 0;
  session = engine.tinyasr_session_new(model, code[0], engine.tinyasr_clock(), 1, 0, why, 512);
  const reason = read(why);
  free(code);
  free([why, 512]);
  if (!session) throw new Error(reason || 'Dictation could not start.');
}

function drop() {
  if (session) engine.tinyasr_session_free(session);
  session = 0;
}

function hear(sound) {
  const at = engine.tinyasr_alloc(sound.length * 4);
  new Float32Array(memory.buffer, at, sound.length).set(sound);
  const heard = JSON.parse(read(engine.tinyasr_session_push(session, at, sound.length)));
  engine.tinyasr_dealloc(at, sound.length * 4);
  return heard;
}

onmessage = async ({ data }) => {
  try {
    if (data.type === 'init') {
      try {
        if (!data.shared) throw null;
        await threaded(data.shared, data.threads);
      } catch {
        single(data.plain);
      }
      load(new Uint8Array(data.pack), new Uint8Array(data.silence));
      postMessage({ type: 'ready', threads: helpers + 1 });
    } else if (data.type === 'start') begin(data.language);
    else if (data.type === 'audio' && session)
      postMessage({ type: 'heard', take: data.take, events: hear(data.sound) });
    else if (data.type === 'stop') {
      const events = session ? JSON.parse(read(engine.tinyasr_session_finish(session))) : [];
      drop();
      postMessage({ type: 'done', take: data.take, events });
    } else if (data.type === 'drop') drop();
  } catch (error) {
    postMessage({ type: 'error', text: String(error?.message ?? error) });
  }
};
