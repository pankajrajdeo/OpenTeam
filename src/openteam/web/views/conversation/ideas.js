// Under the box of the first conversations: one thing to do. Where no AI is connected, that; else a first task to choose. A press writes the
// first words with one blank to fill, and sets who answers, what they may do and whether they read the web. Nothing is sent.
import { $, h } from '../../parts/element.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { addProject } from '../project/projects.js';
import { talks } from '../talks.js';
import { blanks, fail, giveBack, lend, mark, setting, write } from './compose.js';
import { couple } from './composer/second.js';
import { answered, connect, connectSign, connects, isFirst, look, roll } from './first.js';
import { makeStarters, newTeam, startersDue } from './starters.js';

const FEW = 3; // with this many conversations a person knows what to write

// `folder`: what the dialog asks where no project is chosen. All but the last only read.
const CARDS = [
  {
    title: 'Get a second opinion',
    about: 'Two AIs answer on their own, check each other, and show where they differ',
    pair: true,
    access: 'read',
    web: true,
    blank: '[your question or plan]',
    words: 'What do you think of this, and what would you do? [your question or plan]',
  },
  {
    title: 'Understand a folder of documents',
    about: 'What is in it, in plain words, and where it says so',
    folder: 'Which folder should your team read?',
    access: 'read',
    web: false,
    blank: '[your question]',
    words:
      'Read the documents in this folder and explain them in plain words. Name the document for each thing you say. I want to know: [your question]',
  },
  {
    title: 'Check my draft for mistakes',
    about: 'Facts, logic and language, each with a suggestion',
    access: 'read',
    web: true,
    blank: '[paste it here, or add the file with +]',
    words:
      'Check my draft for mistakes in facts, logic and language. List each one with a suggestion.\n\n[paste it here, or add the file with +]',
  },
  {
    title: 'Research a question, with sources',
    about: 'Searches the web and gives the address for each claim',
    access: 'read',
    web: true,
    blank: '[your question]',
    words: 'Research this on the web and give the source of each claim: [your question]',
  },
  {
    title: 'Fix something in my code',
    about: 'Finds the cause, and asks you before it changes a file',
    folder: 'Which folder holds your code?',
    access: 'ask',
    web: true,
    blank: '[what goes wrong, and when]',
    words: 'Something does not work: [what goes wrong, and when]. Find the cause and repair it.',
  },
];
for (const card of CARDS) blanks.add(card.blank);

let team = null; // made by the task that is being written
let second = false; // the person wants two and has one: how to get another
let sign = '';

async function begin(card) {
  if (card.folder && !setting().project) {
    addProject((name) => {
      hooks.choose(name);
      begin(card);
    }, card.folder);
    return;
  }
  if (card.pair && answered() && !couple()) {
    second = true;
    drawIdeas();
    $('ideas').querySelector('a, button')?.focus();
    return;
  }
  lend({ access: card.access, web: card.web }, !!card.pair);
  write(card.words);
  mark(card.blank);
  drawIdeas();
  if (!startersDue()) return;
  try {
    const names = await makeStarters(); // waits until the programs have answered
    team = names.length ? names : null;
  } catch (error) {
    fail(error.message);
  }
  drawIdeas();
}

const row = (card) =>
  h(
    'li',
    {},
    h(
      'button',
      { type: 'button', onclick: () => begin(card) },
      h('b', {}, card.title),
      h(
        'span',
        {},
        card.pair && answered() && !couple() ? 'Needs a second AI program. See which ones fit' : card.about,
      ),
    ),
  );
// On a phone no folder can be added, so what needs one is offered only where there is one.
const offered = () => CARDS.filter((c) => !(c.folder && app.me.device && !setting().project));

export function drawIdeas() {
  const box = $('ideas');
  const fresh = !app.id && !!app.me && !!app.rooms;
  if (!fresh) team = null;
  if (fresh) look(); // whether an AI is signed in
  const written = !!$('text').value.trim();
  const now = JSON.stringify([
    fresh && [
      answered(),
      isFirst(),
      connects(),
      connectSign(),
      talks().length < FEW,
      second,
      !!couple(),
      !!setting().project,
    ],
    team,
    app.sending.has(''),
  ]);
  box.classList.toggle('spent', written && !connects()); // it keeps its room, so that the box does not jump
  if (now === sign) return;
  sign = now;
  box.hidden = !fresh || app.sending.has('') || (!connects() && talks().length >= FEW && !team);
  if (box.hidden) {
    box.replaceChildren();
    return;
  }
  if (couple()) second = false;
  if (connects() || second) {
    box.replaceChildren(
      connect(
        second &&
          (() => {
            second = false;
            drawIdeas();
            $('ideas').querySelector('button')?.focus();
          }),
      ),
    );
    return;
  }
  // An answer that comes in must not take the focus from the task or the button that has it.
  const focused = [...box.querySelectorAll('button, a')].indexOf(document.activeElement);
  box.replaceChildren(
    h('ul', { class: 'tasks' }, offered().map(row)),
    isFirst() ? roll() : '',
    team
      ? newTeam(team, () => {
          team = null;
          drawIdeas();
          $('text').focus();
        })
      : '',
  );
  if (focused >= 0) box.querySelectorAll('button, a')[focused]?.focus({ preventScroll: true });
}

$('text').addEventListener('input', () => {
  if (!app.id && !$('text').value) giveBack(); // the words of a card are gone, and so is what it had set
  drawIdeas();
});
