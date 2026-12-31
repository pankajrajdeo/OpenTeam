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

async function file(name) {
  const reply = await fetch(`/api/voice/${encodeURIComponent(name)}`, { credentials: 'same-origin' });
  if (!reply.ok) throw new Error('A part of the speech model is missing. Download it again.');
  if (!name.endsWith('.gz')) return reply.arrayBuffer();
  return new Response(reply.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}

const words = (list) => (list ?? []).map((w) => w.text).join(' ');

export class Dictation {
  #worker;
  #pack;
  #ready;
  #idle;
  #sound;
  #take = 0;
  #kept = [];
  #end;
  onwords = () => {};
  onlevel = () => {};
  onfail = () => {};

  // The engine stays in memory for a while, so that the next dictation starts at once.
  async #load(pack) {
    clearTimeout(this.#idle);
    if (this.#worker && this.#pack === pack) return this.#ready;
    this.unload();
    this.#pack = pack;
    const worker = (this.#worker = new Worker('/voice/voice-worker.js'));
    this.#ready = (async () => {
      const fast = WebAssembly.validate(SIMD) ? '-relaxed' : '';
      const shared = self.crossOriginIsolated && navigator.hardwareConcurrency > 2;
      const [plain, threads, model, silence] = await Promise.all([
        file(`tinyasr${fast}.wasm`),
        shared ? file(`tinyasr-mt${fast}.wasm`) : null,
        file(pack),
        file('silero_vad.onnx.gz'),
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
      worker.onerror = () => this.#fail(new Error('The speech engine stopped. Try again.'));
    })();
    this.#ready.catch(() => this.unload());
    return this.#ready;
  }

  async start(pack, language) {
    const take = ++this.#take;
    this.#kept = [];
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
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
      // Sound is kept while the engine loads, so the first words are not lost.
      const early = [];
      await context.audioWorklet.addModule('/voice/voice-mic.js');
      if (take !== this.#take) return false;
      const mic = new AudioWorkletNode(context, 'mic', {
        numberOfOutputs: 0,
        channelCount: 1,
        channelCountMode: 'explicit',
      });
      let send = (piece) => early.push(piece);
      mic.port.onmessage = ({ data }) => {
        if (take === this.#take) {
          this.onlevel(data.level);
          send(data.piece);
        }
      };
      context.createMediaStreamSource(stream).connect(mic);
      stream.getTracks()[0].onended = () =>
        take === this.#take && this.#fail(new Error('The microphone was disconnected. What you said so far is kept.'));
      await context.resume();
      await this.#load(pack);
      if (take !== this.#take) return false;
      this.#worker.postMessage({ type: 'start', language });
      send = (sound) => this.#worker?.postMessage({ type: 'audio', sound, take }, [sound.buffer]);
      early.forEach(send);
    } catch (error) {
      this.#silence();
      throw error;
    }
    return true;
  }

  #hear(data) {
    if (data.type === 'error') return this.#fail(new Error(`Dictation stopped: ${data.text}`));
    if (data.take !== this.#take) return;
    let open = '';
    for (const event of data.events ?? []) {
      if (event.type === 'commit') {
        this.#kept.push(words(event.words));
        open = '';
      }
      if (event.type === 'partial') open = [words(event.open), words(event.tail)].filter(Boolean).join(' ');
    }
    if (data.type === 'heard' && data.events.length) this.onwords([...this.#kept, open].filter(Boolean).join(' '));
    if (data.type === 'done') this.#end?.([...this.#kept, open].filter(Boolean).join(' '));
  }

  #silence() {
    this.#sound?.stream.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    this.#sound?.context.close().catch(() => {});
    this.#sound = null;
  }

  #fail(error) {
    this.#take++;
    this.#silence();
    this.#end?.(null);
    this.unload();
    this.onfail(error);
  }

  #rest() {
    clearTimeout(this.#idle);
    this.#idle = setTimeout(() => this.unload(), IDLE_MS);
  }

  // The words said until now; null when the engine gave up.
  async finish() {
    this.#silence();
    const take = this.#take;
    const last = await new Promise((resolve) => {
      this.#end = resolve;
      setTimeout(resolve, 15000, null);
      this.#worker?.postMessage({ type: 'stop', take });
    });
    this.#end = null;
    this.#rest();
    return last;
  }

  cancel() {
    this.#take++;
    this.#silence();
    this.#worker?.postMessage({ type: 'drop' });
    this.#rest();
  }

  unload() {
    clearTimeout(this.#idle);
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
