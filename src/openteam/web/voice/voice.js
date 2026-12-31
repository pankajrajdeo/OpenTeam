// Dictation on this computer: the microphone's sound goes to a worker in this page and nowhere else.
const SIMD = Uint8Array.of(
  0,
  97,
  115,
  109,
  1,
  0,
  0,
  0,
  1,
  5,
  1,
  96,
  0,
  1,
  123,
  3,
  2,
  1,
  0,
  10,
  15,
  1,
  13,
  0,
  65,
  1,
  253,
  15,
  65,
  2,
  253,
  15,
  253,
  128,
  2,
  11,
);
const IDLE_MS = 5 * 60000;

export const supported = () =>
  isSecureContext && !!navigator.mediaDevices?.getUserMedia && 'AudioWorkletNode' in window && 'WebAssembly' in window;

// Under the address of this version, so that the browser keeps them for a start without a connection.
const beside = (name) => new URL(name, import.meta.url).pathname;

// `gone`: there is no way to it just now, so it is worth asking again.
async function file(name) {
  let reply;
  try {
    reply = await fetch(`/api/voice/${encodeURIComponent(name)}`, { credentials: 'same-origin' });
    if (reply.status === 404) throw new Error('A part of the speech model is missing. Download it again.');
    if (!reply.ok) throw Object.assign(new Error('The speech model cannot be read just now.'), { gone: true });
    if (!name.endsWith('.gz')) return await reply.arrayBuffer();
    return await new Response(reply.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  } catch (error) {
    throw reply?.status === 404 ? error : Object.assign(error, { gone: true });
  }
}

const words = (list) => (list ?? []).map((w) => w.text).join(' ');

const RATE = 16000;
const LONGEST = 5 * 60 * RATE; // sound that waits for its words. What is older is given up, so that memory does not fill
const PAUSES = [500, 1000, 2000, 4000]; // ms before another try; the last one again and again
const FALLS = 3; // so often the engine may stop in one dictation
const wait = (ms) => new Promise((go) => setTimeout(go, ms));
// After a while, or at once when the computer is back on the net.
async function soon(ms) {
  const end = new AbortController();
  const back = new Promise((go) => addEventListener('online', go, { once: true, signal: end.signal }));
  await Promise.race([wait(ms), back]);
  end.abort();
}

// Sound is kept in memory until its words are certain. When the connection breaks before the engine is loaded, or the
// engine stops, it starts again and hears the rest once more. Nothing of the sound is stored.
export class Dictation {
  #worker;
  #pack; // what is loaded
  #want; // what this dictation needs
  #language;
  #ready;
  #idle;
  #sound;
  #take = 0;
  #kept = []; // the words that are certain
  #open = '';
  #held = []; // [{ sound, end }]: end in samples since the engine's session began
  #fed = 0; // samples of this session
  #up = false; // the engine listens
  #end;
  #falls = 0;
  onwords = () => {};
  onlevel = () => {};
  onfail = () => {};
  onstate = () => {}; // on, late (no way to the model), again (the engine stopped), muted, gone (no microphone any more)

  // The engine stays in memory for a while, so that the next dictation starts at once.
  async #load(pack) {
    clearTimeout(this.#idle);
    if (this.#worker && this.#pack === pack) return this.#ready;
    this.unload();
    this.#pack = pack;
    const worker = (this.#worker = new Worker(beside('voice-worker.js')));
    // The file of the worker itself may not come either.
    const lost = new Promise((_, reject) => {
      worker.onerror = () => reject(Object.assign(new Error('The speech engine could not be loaded.'), { gone: true }));
    });
    lost.catch(() => {});
    this.#ready = (async () => {
      const fast = WebAssembly.validate(SIMD) ? '-relaxed' : '';
      const shared = self.crossOriginIsolated && navigator.hardwareConcurrency > 2;
      const [plain, threads, model, silence] = await Promise.race([
        lost,
        Promise.all([
          file(`tinyasr${fast}.wasm`),
          shared ? file(`tinyasr-mt${fast}.wasm`) : null,
          file(pack),
          file('silero_vad.onnx.gz'),
        ]),
      ]);
      await new Promise((resolve, reject) => {
        worker.onerror = () => reject(new Error('The speech engine could not start in this browser.'));
        worker.onmessage = ({ data }) => (data.type === 'ready' ? resolve() : reject(new Error(data.text)));
        worker.postMessage({
          type: 'init',
          plain,
          shared: threads,
          threads: Math.min(4, navigator.hardwareConcurrency - 1),
          pack: model,
          silence,
        });
      });
      worker.onmessage = ({ data }) => this.#hear(data);
      worker.onerror = () => this.#fell(new Error('The speech engine stopped. Try again.'));
    })();
    this.#ready.catch(() => this.unload());
    return this.#ready;
  }

  // Until the engine listens: tries again as long as this dictation goes on.
  async #listen(take) {
    this.#up = false;
    for (let n = 0; take === this.#take; n++) {
      try {
        await this.#load(this.#want);
        if (take !== this.#take) return;
        this.#worker.postMessage({ type: 'start', language: this.#language });
        this.#fed = 0;
        this.#up = true;
        const again = this.#held;
        this.#held = [];
        for (const { sound } of again) this.#feed(sound);
        this.onstate('on');
        if (this.#end) this.#worker.postMessage({ type: 'stop', take });
        return;
      } catch (error) {
        if (take !== this.#take) return;
        if (!error.gone) return this.#fell(error);
        this.onstate('late');
        await soon(PAUSES[Math.min(n, PAUSES.length - 1)]);
      }
    }
  }

  #feed(sound) {
    this.#fed += sound.length;
    this.#held.push({ sound, end: this.#fed });
    while (this.#fed - this.#held[0].end > LONGEST) this.#held.shift();
    if (this.#up) this.#worker.postMessage({ type: 'audio', sound, take: this.#take });
  }

  async #microphone(take) {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const track = stream.getTracks()[0];
    // Another microphone may be there, such as that of the computer when the earphones are taken out.
    track.onended = async () => {
      if (take !== this.#take || !this.#sound) return;
      try {
        await wait(400);
        const next = await this.#microphone(take);
        if (take !== this.#take || !this.#sound) return next.getTracks().forEach((t) => t.stop());
        this.#sound.stream = next;
        this.#sound.context.createMediaStreamSource(next).connect(this.#sound.mic);
      } catch {
        if (take === this.#take) this.onstate('gone');
      }
    };
    // A call, or the key that switches the microphone off.
    track.onmute = () => take === this.#take && this.onstate('muted');
    track.onunmute = () => take === this.#take && this.onstate(this.#up ? 'on' : 'late');
    return stream;
  }

  // True when the microphone is open; the engine may still be on its way.
  async start(pack, language) {
    const take = ++this.#take;
    this.#kept = [];
    this.#held = [];
    this.#open = '';
    this.#fed = this.#falls = 0;
    this.#up = false;
    this.#end = null;
    let stream;
    try {
      stream = await this.#microphone(take);
    } catch (error) {
      throw new Error(
        {
          NotAllowedError:
            'The microphone is not allowed for this page. Allow it in the browser’s site settings, then try again.',
          NotFoundError: 'No microphone was found. Connect one, then try again.',
        }[error.name] ?? 'The microphone could not be used. Another app may hold it.',
      );
    }
    if (take !== this.#take) {
      stream.getTracks().forEach((t) => t.stop());
      return false;
    }
    const context = new AudioContext();
    this.#sound = { stream, context };
    try {
      await context.audioWorklet.addModule(beside('voice-mic.js'));
      if (take !== this.#take) return false;
      const mic = new AudioWorkletNode(context, 'mic', {
        numberOfOutputs: 0,
        channelCount: 1,
        channelCountMode: 'explicit',
      });
      this.#sound.mic = mic;
      mic.port.onmessage = ({ data }) => {
        if (take !== this.#take) return;
        this.onlevel(data.level);
        this.#feed(data.piece);
      };
      context.createMediaStreamSource(stream).connect(mic);
      // A phone stops the sound during a call or in the background.
      context.onstatechange = () => this.#wake();
      document.addEventListener('visibilitychange', this.#wake);
      await context.resume();
    } catch (error) {
      this.#silence();
      throw error;
    }
    this.#want = pack;
    this.#language = language;
    this.#listen(take);
    return true;
  }

  #wake = () => {
    const context = this.#sound?.context;
    if (context && !['running', 'closed'].includes(context.state) && !document.hidden) context.resume().catch(() => {});
  };

  #hear(data) {
    if (data.type === 'error') return this.#fell(new Error(`Dictation stopped: ${data.text}`));
    if (data.take !== this.#take) return;
    let open = '';
    for (const event of data.events ?? []) {
      if (event.type === 'commit') {
        this.#kept.push(words(event.words));
        open = '';
        // The sound of these words is not needed again.
        const until = (event.words?.at(-1)?.end ?? 0) * RATE;
        while (this.#held[0]?.end <= until) this.#held.shift();
      }
      if (event.type === 'partial') open = [words(event.open), words(event.tail)].filter(Boolean).join(' ');
    }
    if (data.type === 'done' || data.events.length) this.#open = open;
    if (data.type === 'heard' && data.events.length) this.onwords(this.#text());
    if (data.type === 'done') this.#end?.(this.#text());
  }

  #text() {
    return [...this.#kept, this.#open].filter(Boolean).join(' ');
  }

  // The engine stopped: a new one hears again what has no certain words yet.
  #fell(error) {
    const take = this.#take;
    this.unload();
    if (!this.#sound && !this.#end) return;
    if (++this.#falls >= FALLS) return this.#fail(error);
    this.onstate('again');
    this.#listen(take);
  }

  #silence() {
    document.removeEventListener('visibilitychange', this.#wake);
    this.#sound?.stream.getTracks().forEach((t) => {
      t.onended = t.onmute = t.onunmute = null;
      t.stop();
    });
    this.#sound?.context.close().catch(() => {});
    this.#sound = null;
  }

  #fail(error) {
    this.#take++;
    this.#silence();
    this.#held = [];
    this.#end?.(null);
    this.unload();
    this.onfail(error);
  }

  #rest() {
    clearTimeout(this.#idle);
    this.#idle = setTimeout(() => this.unload(), IDLE_MS);
  }

  // The words said until now; null when the engine gave up. Without a way to the model it waits for one.
  async finish() {
    this.#silence();
    const take = this.#take;
    let watch;
    const last = await new Promise((resolve) => {
      this.#end = resolve;
      if (this.#up) this.#worker.postMessage({ type: 'stop', take });
      // An engine that does not answer is started again. It hears about twice as fast as one speaks.
      let quiet = 0;
      watch = setInterval(() => {
        const secs = this.#held.reduce((sum, x) => sum + x.sound.length, 0) / RATE;
        quiet = this.#up ? quiet + 1 : 0;
        if (quiet > 15 + secs * 2) {
          quiet = 0;
          this.#fell(new Error('The speech engine does not answer.'));
        }
      }, 1000);
    });
    clearInterval(watch);
    this.#end = null;
    this.#held = [];
    this.#rest();
    return last;
  }

  cancel() {
    this.#take++;
    this.#silence();
    this.#held = [];
    this.#end?.(null);
    this.#worker?.postMessage({ type: 'drop' });
    this.#rest();
  }

  unload() {
    clearTimeout(this.#idle);
    this.#up = false;
    this.#worker?.terminate();
    this.#worker = this.#pack = this.#ready = null;
  }
}

// The model writes names as it hears them: "anti-gravity". Put the known ones right.
export function correct(text, names) {
  const known = new Map(
    names
      .filter((n) => n.replace(/[^\p{L}\p{N}]/gu, '').length >= 5)
      .map((n) => [n.replace(/[^\p{L}\p{N}]/gu, '').toLowerCase(), n]),
  );
  if (!known.size) return text;
  const parts = text.split(' ');
  for (let i = 0; i < parts.length; i++) {
    for (let n = Math.min(3, parts.length - i); n > 0; n--) {
      const said = parts.slice(i, i + n).join(' ');
      const [, before, core, after] = said.match(/^([^\p{L}\p{N}@]*)(.*?)([^\p{L}\p{N}]*)$/u);
      if (/[.,;:!?]\s/.test(core)) continue;
      const name = known.get(core.replace(/[^\p{L}\p{N}]/gu, '').toLowerCase());
      if (name) {
        parts.splice(i, n, before + name + after);
        break;
      }
    }
  }
  return parts.join(' ');
}
