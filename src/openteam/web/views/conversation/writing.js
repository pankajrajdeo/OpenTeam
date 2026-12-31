// An answer while it is written.
import { h } from '../../parts/element.js';
import { update as refill } from '../../parts/text.js';

const still = matchMedia('(prefers-reduced-motion: reduce)');

// Text comes in uneven pieces. It is let out a few words at a time, and each word fades in softly, one a little after the other.
const PACE = 90;
const APPEAR = 700; // --appear in tokens.css
export class Writing {
  constructor(box, context) {
    Object.assign(this, { box, context, text: '', shown: 0, phrases: [], timer: 0 });
  }

  set(text) {
    if (text === this.text) return;
    if (!text.startsWith(this.text.slice(0, this.shown))) {
      this.shown = 0;
      this.phrases = [];
    }
    this.text = text;
    this.box.hidden = !text;
    if (still.matches || (!this.box.isConnected && this.shown)) {
      this.shown = text.length;
      this.draw();
      return;
    }
    if (!this.timer) this.timer = setInterval(() => this.step(), PACE);
  }

  step() {
    const left = this.text.length - this.shown;
    if (left > 0) {
      let to = this.shown + Math.max(14, Math.ceil(left / 7));
      while (to < this.text.length && !/\s/.test(this.text[to])) to++;
      const from = this.shown;
      this.shown = Math.min(to, this.text.length);
      const words = [...this.text.slice(from, this.shown).matchAll(/\s*\S+\s*/g)];
      words.forEach((w, i) =>
        this.phrases.push({ from: from + w.index, at: performance.now() + (PACE * i) / words.length }),
      );
      this.draw();
    } else if (!this.phrases.length) {
      clearInterval(this.timer);
      this.timer = 0;
    }
    this.phrases = this.phrases.filter((p) => performance.now() - p.at < APPEAR + PACE);
  }

  // Blocks that did not change stay as they are. In the others, what lies behind the first phrase that still fades is
  // wrapped; the letters are counted from the end of the text.
  draw() {
    const now = performance.now();
    refill(this.box, this.text.slice(0, this.shown), { ...this.context, live: true });
    const first = this.phrases[0];
    if (!first || still.matches) return;
    let end = this.shown;
    for (const block of [...this.box.children].reverse()) {
      if (end <= first.from) break;
      const long = block.textContent.length;
      if (!block.faded && !block.matches('figure, .table, .math')) {
        block.classList.remove('fresh');
        block.faded = true;
        this.fade(block, end, first.from, now);
      }
      end -= long + 1;
    }
  }

  fade(block, last, least, now) {
    const walk = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walk.nextNode()) nodes.push(walk.currentNode);
    let end = last;
    for (const node of nodes.reverse()) {
      const from = end - node.length;
      if (end <= least) break;
      for (const p of this.phrases.filter((x) => x.from < end).reverse()) {
        const at = Math.max(0, p.from - from);
        if (at >= node.length) continue;
        const part = at ? node.splitText(at) : node;
        const span = h('span', { class: 'fresh' });
        span.style.animationDelay = `${Math.round(p.at - now)}ms`;
        part.replaceWith(span);
        span.append(part);
        if (!at) break;
      }
      end = from;
    }
  }
}
