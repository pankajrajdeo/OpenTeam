// Who gets the message, and the sentence that says what happens when it is sent. The usual way needs no sentence.
import { label, list, who } from '../../../parts/words.js';
import { handle } from '../talk.js';
import { WAYS, inOrder, parts } from './ways.js';

// The names in the text decide, so nothing else is kept. An open question gets the message, unless it names someone else.
export function goes({ names, question, people, way, pair }) {
  if (question && (!names.length || (names.length === 1 && names[0] === question.sender.toLowerCase())))
    return { question, to: [] };
  if (names.includes('crew')) return { to: ['crew'] };
  if (pair && names.length < 2) return { to: pair, way: 'deliberation' };
  const found = names.map((n) => people.find((p) => p.name.toLowerCase() === n));
  const team = found.find((p) => p?.team)?.team;
  // Only members and programs can be put together; a seat of this conversation is asked where it is.
  const free = names.length > 1 && !team && !found.some((p) => p?.seat);
  return { to: names, team, way: free ? (way ?? null) : null };
}

const several = (names, one, more) => (names.length > 1 ? more : one);

function together(names, way, given, reads) {
  const does = given ?? parts(way, names.length);
  if (way === 'relay')
    return names
      .map(
        (n, i) =>
          `${i && i === names.length - 1 ? 'then ' : ''}${n} ${does[i] === 'works' && reads ? 'proposes' : does[i]}`,
      )
      .join(', ');
  if (way === 'review')
    return `${names[0]} ${reads ? 'proposes' : 'builds'}, ${list(names.slice(1))} ${several(names.slice(1), 'reviews', 'review')}`;
  if (way === 'deliberation')
    return `${names.length > 2 ? 'All' : list(names)} answer, then check each other. That uses about twice as much of each limit.`;
  return names.length > 1
    ? `${names.length > 3 ? `All ${names.length}` : list(names)} start at the same time`
    : `${names[0]} starts`;
}

// Where the whole sentence does not fit into one line.
const brief = (way, n) =>
  way === 'parallel'
    ? `${n > 2 ? `All ${n}` : 'Both'} start at the same time`
    : way === 'share'
      ? 'One list of tasks'
      : way === 'deliberation'
        ? `${n > 2 ? 'All' : 'Two'} answers and a check: twice the use`
        : WAYS[way][0];

// Returns { words, short, kind }: `way`, `when` and `blocked` open a menu, `warn` stands out. Or null.
export function sentence(s) {
  const say = (words, kind = '', short = words) => ({ words, kind, short });
  const { to, team, way, question } = s.goes;
  if (s.voice)
    return say(
      {
        wait: 'Getting the microphone ready…',
        ask: 'Waiting for the microphone. Your browser or your Mac may be asking you to allow it.',
        warm: 'You can speak. The words come in a moment.',
        on: s.touch ? 'Listening' : 'Listening. Enter ends it, Escape discards it.',
        late: 'No connection. Keep talking: what you say is kept, and the words come when it is back.',
        again: 'Keep talking. What you say is kept, and the words come in a moment.',
        muted: 'The microphone is off, or a call uses it. What you said is kept.',
        end: 'Writing down the last words…',
        endlate: 'No connection. What you said is kept and written down when it is back. Escape discards it.',
      }[s.voice],
      '',
      s.voice === 'on' ? 'Listening' : undefined,
    );
  if (s.offline) return say('No connection. What you write is kept here.', 'warn', 'No connection, text is kept');
  if (s.blocked) return say(`OpenTeam cannot read the folder of ${s.blocked}`, 'blocked');
  if (s.uploading)
    return say(`You can send when ${s.uploading > 1 ? `all ${s.uploading} files are` : 'the file is'} here`);
  if (s.reading) return say('You can send when the address is read');
  if (s.failed && s.full)
    return say(`Goes without the ${s.failed > 1 ? `${s.failed} files` : 'file'} that failed`, 'warn');
  if (question) return null;
  if (s.lacks) return say(s.lacks, 'lacks');
  if (team && to.length > 1) return say(`Write to ${label(team.name)} alone, without other names`, 'warn');
  if (team?.problem) return say(team.problem, 'warn');
  const crew = s.gets.includes('lead');
  const direct = !to.length && !crew; // a conversation with these members alone
  const names = (direct ? s.gets : to).map(label);
  if (s.busy.length && (s.full || to.length)) {
    const at = s.busy.filter((n) => s.gets.includes(n.toLowerCase()));
    const subject = crew ? 'The team' : list(at.map(label));
    if (s.now)
      return at.length
        ? say(
            `${list(at.map((n) => (n === 'lead' ? 'The lead' : label(n))))} ${several(at, 'stops and reads', 'stop and read')} it now`,
            'when',
          )
        : say(`Nobody you write to is working. To stop ${who(s.busy[0])}, write to @${handle(s.busy[0])}`, 'when');
    const idle = crew ? [] : names.filter((n) => !at.map(label).includes(n));
    if (crew || at.length)
      return say(
        `${subject} ${crew || at.length < 2 ? 'reads' : 'read'} it after this step${idle.length ? `, ${list(idle)} ${several(idle, 'starts', 'start')}` : ''}`,
        'when',
        idle.length ? 'Who is free starts, the others follow' : undefined,
      );
  }
  if (team) {
    const members = inOrder(team.members);
    const words =
      team.way === 'share'
        ? 'They share one list of tasks'
        : together(
            members.map((m) => label(m.name)),
            team.way,
            members.map((m) => m.part),
            s.reads,
          );
    return say(
      `${label(team.name)}: ${words}`,
      'way',
      members.length > 1
        ? `${label(team.name)}: ${brief(team.way, members.length).replace(/^\w/, (c) => c.toLowerCase())}`
        : undefined,
    );
  }
  if (!crew && !direct)
    return say(
      together(names, way ?? 'parallel', null, s.reads),
      s.choice ? 'way' : '',
      names.length > 1 ? brief(way ?? 'parallel', names.length) : undefined,
    );
  return s.lead ? say(`${s.lead} leads`) : null;
}
