# Pattern reference

Every pattern the scorer counts, with its weight (1 = mild, 3 = strong tell) and what to try instead.
Patterns are case-insensitive. Markdown code, URLs and link targets are never checked.

## Stock phrases

| ID | Weight | Catches | Try instead |
|---|---|---|---|
| `delve` | 3 | 'delve' is the best-known AI tell | look at, dig into, cover |
| `tapestry` | 3 | 'tapestry' as a metaphor | say what the parts are |
| `testament` | 3 | 'a testament to' | shows, proves |
| `fast-paced-world` | 3 | a stock opener about 'today's world' | start with your actual point |
| `landscape` | 2 | 'landscape' as a metaphor | market, field, rules, or name the specific thing |
| `navigate` | 2 | 'navigate the complexities' | handle, deal with, work through |
| `realm` | 2 | 'in the realm of' | in, for |
| `embark` | 3 | 'embark on a journey' | start, begin |
| `journey` | 1 | 'journey' for a process | process, path, or the steps themselves |
| `unlock` | 2 | 'unlock the potential' | get, use, make possible |
| `game-changer` | 2 | 'game-changer' | say what changes and by how much |
| `seamless` | 1 | 'seamless' | smooth, without extra steps, or drop it |
| `elevate` | 2 | 'elevate your ...' | improve, raise |
| `harness` | 2 | 'harness the power of' | use |
| `cutting-edge` | 1 | hype adjective | say what's new about it |
| `pivotal` | 1 | inflated importance word | important, key, or show why it matters |
| `crucial` | 1 | 'plays a crucial role' | say what it does |
| `foster` | 1 | 'foster' | build, encourage, help |
| `underscore` | 1 | 'underscores' | shows, highlights |
| `showcase` | 1 | 'showcase' | show |
| `multifaceted` | 2 | 'the multifaceted nature of' | name the facets |
| `ever-evolving` | 2 | 'ever-evolving' | changing, or say how |
| `dive-into` | 1 | 'let's dive into' | cut it, or 'here's how X works' |
| `look-no-further` | 3 | 'look no further' | cut it |
| `whether-youre` | 2 | 'Whether you're a beginner or an expert' | name the reader you actually mean |
| `at-the-end-of-the-day` | 2 | 'at the end of the day' | in the end, or cut it |
| `robust` | 1 | 'robust' | reliable, strong, or say what it withstands |
| `leverage` | 1 | 'leverage' as a verb | use |
| `synergy` | 2 | 'synergy' | say what works better together |
| `empower` | 1 | 'empower' | let, help, give |
| `revolutionize` | 2 | 'revolutionize' | change, improve, and by how much |
| `treasure-trove` | 3 | ornamental word | many, key, busy, or be specific |
| `transformative` | 1 | 'transformative' | say what it changes |
| `meticulous` | 2 | 'meticulous' | careful, or show the care |
| `comprehensive-guide` | 2 | 'the ultimate guide' | guide, or say what it covers |

## Filler and hedges

| ID | Weight | Catches | Try instead |
|---|---|---|---|
| `important-to-note` | 2 | 'it's important to note that' | cut it and state the point |
| `should-be-noted` | 2 | 'it should be noted that' | cut it |
| `in-order-to` | 1 | 'in order to' | to |
| `due-to-the-fact` | 2 | 'due to the fact that' | because |
| `at-this-point` | 1 | 'at this point in time' | now |
| `wide-range` | 1 | 'a wide range of' | many, or list them |
| `intensifiers` | 1 | intensifier + vague adjective | pick a stronger word or give a number |
| `hedge` | 1 | hedge | commit, or say what the exception is |
| `transitions` | 1 | formal connector opening a sentence | often cut; 'also', 'so', 'and' read more naturally |
| `in-conclusion` | 2 | 'In conclusion,' | end on the point itself |
| `when-it-comes-to` | 1 | 'when it comes to' | for, in, with |
| `the-fact-that` | 1 | 'the fact that' | rewrite around the verb |
| `serves-as` | 1 | 'serves as a' | is |
| `ability-to` | 1 | 'has the ability to' | can |

## Template sentences

| ID | Weight | Catches | Try instead |
|---|---|---|---|
| `not-just` | 3 | 'It's not just X, it's Y' | say Y directly |
| `not-only-but` | 1 | 'not only ... but also' | and, or two sentences |
| `reveal-question` | 3 | set-up question ('The result? ...') | just say it |
| `lets-be-honest` | 2 | chatty set-up phrase | cut it |
| `imagine` | 2 | 'Imagine a world where' | start with the real situation |
| `from-x-to-y` | 1 | 'From X to Y,' opener | name what you mean |
| `rhetorical-q` | 1 | hook question | start with the answer |

## Chatbot openers and sign-offs

| ID | Weight | Catches | Try instead |
|---|---|---|---|
| `hope-this-helps` | 3 | chatbot sign-off | cut it |
| `let-me-know` | 2 | stock sign-off | cut it, or ask one specific question |
| `great-question` | 3 | 'Great question!' | cut it |
| `as-an-ai` | 3 | 'As an AI' | cut it |
| `certainly` | 2 | 'Certainly!' opener | cut it |
| `happy-to-help` | 2 | 'I'm happy to help' | cut it |

## Formatting tics

| ID | Weight | Catches |
|---|---|---|
| `emoji-bullets` | 2 each | two or more lines that start with an emoji |
| `emoji` | 1 | three or more other emoji |
| `bold` | 2 | four or more bold phrases, more than 1.5 per 100 words |
| `label-bullets` | 2 | four or more bullets that start with a bold label (`- **Speed:** ...`) |
| `em-dash` | 2 | three or more dashes, more than 1 per 100 words |
| `triplets` | 1 each | three or more lower-case lists of three ("fast, simple, and secure"), more than 0.8 per 100 words |

## Rhythm

Checked when there are at least 8 sentences.

| ID | Penalty | Catches |
|---|---|---|
| `same-length` | 8 | sentence lengths barely vary (spread under 4 words or under a quarter of the average) |
| `long-sentences` | 5 | sentences average more than 26 words |
| `same-opener` | 5 | one word starts at least 4 sentences and a quarter of them |
| `passive` | 4 | more than 35% of sentences are passive |

## How the score is worked out

1. Add up the weights of every pattern found.
2. Divide by the number of words and multiply by 100: points per 100 words.
3. Pattern penalty = 9 × points per 100 words, at most 80.
4. Score = 100 − pattern penalty − rhythm penalties, never below 0.

So one mild pattern in a 300-word text costs 3 points; a stock phrase in every other sentence sinks it. Grades:
85+ clean, 70–84 mostly clean, 50–69 needs work, under 50 reads as generic.

## Profiles

| Profile | Not checked | Half weight |
|---|---|---|
| `general` | – | – |
| `business` | – | leverage, robust, empower, seamless |
| `technical` | robust, leverage, seamless, underscore | in-order-to, transitions, serves-as, triplets |
| `academic` | transitions, hedge, the-fact-that | in-conclusion, underscore, not-only-but |
| `marketing` | – | seamless, cutting-edge, empower, transformative, elevate |

Use `--allow` for words that are right in your text (a product called Seamless, a field where "robust" is a technical term) and `--ignore` to switch off a rule by ID.
