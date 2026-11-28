# How the dancers learn

Three layers. Each can work without the next one.

## 1. Knowledge: the vocabulary and the ontology
- **Moves:** `dance/vocab.py` → `dance/moves.json` → `dance/ontology.ttl`. Each move has:
  - its beats and family (groove, step, footwork, arms, isolation, travel, turn, hit, social);
  - its genres;
  - Laban Effort (weight, time, space, flow ∈ [−1, 1]);
  - energy, syncopation and accent offsets;
  - the HAnim joints it drives, and whether it mirrors or is a check-in.
- **Effort shapes timing.** Sudden moves snap into keys; sustained moves glide; keys marked `hit` always land with a snap.
- **The ontology is queryable.** It builds on El Raheb & Ioannidis' Labanotation-based Dance Ontology (OWL-2, 2011), and each move links to the HAnimMotion that performs it (`dance:performedAs`). Example:

```sparql
PREFIX dance: <https://x3d.dance/ontology#>
SELECT ?m ?s WHERE { ?m a dance:Move ; dance:genre dance:house ; dance:syncopation ?s . FILTER(?s > 0.3) } ORDER BY DESC(?s)
# kick_ball_change 0.9, hand_clap_answer 0.7, heel_toe 0.5, jack 0.4
```

## 2. Evolution: the genome
20 genes (`web/src/genome.js`):

| Group | Genes |
|---|---|
| Timing | `latency`, `laidBack` (pocket), `lockGain`, `jitterMs` |
| Partner | `coupling` (phase pull toward the partner), `checkInBars`, `echo` |
| Body | `bounce` (also scales the pocket), `amplitude`, `armStyle`, `looseness`, `sway`, `counter`, `spring`, `stance` |
| Taste | `energyBias`, `syncLove`, `novelty`, `hitLove` |
| Error | `mistakeRate` |

There is also a 9×9 move-family transition matrix.

- **Seeds:** Ada sits on top of the beat (−8 ms), with sharper arms and more syncopation; Rex is laid back (+22 ms), bouncier and looser.
- **Breeding:** a population of 6 per dancer. Each genome dances a stint of N bars. Then come tournament selection (3), 2 elites, uniform crossover, and Gaussian mutation whose σ shrinks with each generation.

### Offline training under the Loom (`tools/train.mjs`)
The trainer works like this:
- **Limits first:** it copies `dance/limits.json` into the run before generation 0.
- **Fitness = the witnesses** (`web/src/witness.js`), weighted.
- **Reference partner:** each genome is scored as the mean of (its paired partner, a fixed reference partner). Run 1 showed that pairing alone is mostly partner noise.
- **Fold-back:** frame failures are attributed to moves, and frequent ones become proposed rules.
- **Held-out:** the reference pair is compared with the trained pair on clips the run never saw.
- **Receipt:** inputs and shas, results, limitations, not_run.

Never overwrite a receipt: each run gets its own folder. Rules and genomes are adopted by hand, with the reason written next to them (`dance/rules.json`, `dance/trained.json`). The lab starts from those files.

## 3. A human in the loop
**Automatic fitness** for each stint:
- **Musicality:** mean of exp(−(d / 45 ms)²) over the move accents the body hits, where d is the distance to the nearest detected onset.
- **Variety:** move-entropy.
- **Resonance:** the dancers' phase coherence.
- **Lock:** confidence.
- **Penalties:** foot sliding, ROM clamps and slips.

**Your ratings** add ±1 each and weigh ×1.5 against the automatic score. Each rating is logged with the genome, the move, the track and the time.

**The lineage** is every generation's ranked population (genomes, parents, fitness, ratings), hash-chained (SHA-256 of the previous hash plus the record) and embedded in the exported performance's WorldInfo MetadataSet. Change any byte of history and every later hash breaks.

## Switching to learned motion (non-commercial today)
A learned move proposer would plug in as one more candidate source in `Dancer._candidates`. Examples: diffusion or flow models trained on AIST++ or FineDance (FlowerDance, MATHDance, GCDance and others report state of the art there).

Both datasets carry research-use terms; AIST++ requires agreeing to the AIST Dance Video DB terms. So that lane stays behind a flag, and the procedural vocabulary keeps the project licence-clean if it turns commercial.
