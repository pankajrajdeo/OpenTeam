// The ready-made pictures, in the order in which they are offered. A picture is /assets/faces/NAME.webp; what it shows is said to a screen reader.
const numbered = (kind, words) => words.map((about, i) => [`${kind}-${i + 1}`, about]);

export const GROUPS = [
  ['People', numbered('person', [
    'Hair up with a headband', 'Short hair, round glasses', 'Round afro, big smile', 'Grey hair in a low bun', 'Swept-back hair', 'Headscarf',
    'Short red hair', 'Long curls', 'Turban and beard', 'Fair hair with a fringe', 'Short locks', 'Straight dark hair',
    'Shaved head and beard', 'Brown bun, glasses', 'Flat-top hair', 'Dark hair to the shoulder', 'Woolly hat and beard', 'Long hair with a fringe',
    'Short twists, big smile', 'Grey hair, dark glasses frame', 'Hair tied up high', 'Short wavy hair', 'Braids tied back', 'Dark bob, glasses',
    'Short twists and goatee', 'Red curls tied back', 'Wide hat', 'Short hair and moustache', 'Long wavy hair', 'Short hair, talking',
    'Short dark bob', 'Fair hair and beard', 'Large afro', 'Bald with glasses', 'Dark hair, half tied', 'Locks, big smile',
  ])],
  ['Drawn in ink', numbered('ink', [
    'Swept hair, dark jacket', 'Wavy hair to the shoulder', 'Two buns, dotted shirt', 'Tall hair, glasses', 'Headscarf', 'Curly bob, tie',
    'Curls and beard', 'Long hair with a band', 'Flat hair, dark jacket', 'Large wavy hair', 'Short waves, glasses', 'White curls',
    'Straight long hair', 'Curls, patterned shirt', 'High bun', 'Cap', 'Wind in the hair', 'Short hair and beard',
    'Waves to one side, glasses', 'Short curls', 'Small bun, braces', 'Round bob, scarf', 'Short ruffled hair', 'Ponytail',
  ])],
  ['Heroes', [
    ['hero', 'Masked hero'], ['heroine', 'Masked heroine'], ['astronaut', 'Astronaut'], ['pilot', 'Space pilot'], ['wizard', 'Wizard'], ['witch', 'Witch'],
    ['knight', 'Knight'], ['ninja', 'Ninja'], ['pirate', 'Pirate'], ['detective', 'Detective'], ['viking', 'Viking'], ['queen', 'Queen'],
    ['scientist', 'Scientist'], ['explorer', 'Explorer'], ['alien', 'Visitor from space'],
  ]],
  ['Animals', [
    ['raccoon', 'Raccoon'], ['fox', 'Fox'], ['cat', 'Cat'], ['dog', 'Dog'], ['panda', 'Panda'], ['bear', 'Bear'],
    ['owl', 'Owl'], ['tiger', 'Tiger'], ['rabbit', 'Rabbit'], ['lion', 'Lion'], ['koala', 'Koala'], ['penguin', 'Penguin'],
    ['frog', 'Frog'], ['hedgehog', 'Hedgehog'], ['turtle', 'Turtle'], ['octopus', 'Octopus'], ['bee', 'Bee'],
  ]],
  ['Robots and more', [
    ['bot-blue', 'Blue robot'], ['bot-amber', 'Amber robot'], ['bot-green', 'Green robot'], ['bot-rose', 'Rose robot'], ['bot-ink', 'Dark robot with ears'], ['bot-violet', 'Violet robot'],
    ['sun', 'Sun'], ['leaf', 'Leaf'], ['cloud', 'Cloud'], ['star', 'Star'], ['drop', 'Drop'],
  ]],
];
