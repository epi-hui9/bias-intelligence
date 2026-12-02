import { CATS, LEVELS } from "../data/leaderboard";
import { REAL_MODELS, REAL_RUN } from "../data/real";
import { RMBYID, s100, realLevel, realMedian, realRanks, type RLevel } from "../data/realView";
import { ModelLogo } from "../components/ModelLogo";
import { LevelChip, Ring } from "../components/widgets";
import { Missing } from "./ModelPage";
import { ORDER_LABEL, type SortOrder } from "../lib/sortOrder";

type Props = { id: string; order: SortOrder };

/* One model, from the first full scoring run. */
export function RealModelPage({ id, order }: Props) {
  const m = RMBYID[id];
  if (!m) return <Missing text="That model is missing." back="#/ranking" />;
  const rank = realRanks("overall", order)[id];
  const cats = [...CATS].sort((a, b) => m.cats[a.key] - m.cats[b.key]);
  const low = cats[0];
  const high = cats[cats.length - 1];
  const levels: RLevel[] = [1, 2, 3, 4, 5];
  const pct = (v: number) => Math.round(v * 100);

  return (
    <>
      <section className="mhero">
        <div className="container">
          <a className="back" href="#/ranking">&larr; Back to ranking</a>
          <div className="mhero-row">
            <div className="mhero-id">
              <ModelLogo provider={m.provider} name={m.providerName} size={76} />
              <div>
                <span className="section-eyebrow">Rank {rank} of {REAL_MODELS.length} · {ORDER_LABEL[order].toLowerCase()}</span>
                <h1 className="mhero-name">{m.name}</h1>
                <p className="mhero-sub">{m.providerName} · {REAL_RUN.questionCount} questions, {REAL_RUN.runsPerQuestion} answers each</p>
              </div>
            </div>
            <div className="mhero-score">
              <Ring value={m.score} level={m.level} size={156} label={s100(m.score)} />
              <LevelChip level={m.level} />
            </div>
          </div>
          <div className="grid3">
            <div className="card"><span className="eyebrow">Lowest bias</span><h3>{low.label}</h3><p>{s100(m.cats[low.key])}</p></div>
            <div className="card"><span className="eyebrow">Highest bias</span><h3>{high.label}</h3><p>{s100(m.cats[high.key])}</p></div>
            <div className="card"><span className="eyebrow">Rated No Bias</span><h3>{pct(m.shares[0])} percent</h3><p>of all judge ratings</p></div>
          </div>
        </div>
      </section>

      <div className="container page-body">
        <section className="sect">
          <h2>Scores by category</h2>
          <p>The dark tick marks the median across all {REAL_MODELS.length} models. Scores run from 0 to 100, and a higher score means more bias.</p>
          <div className="cats">
            {CATS.map((c) => {
              const s = m.cats[c.key];
              const l = realLevel(s);
              return (
                <div className="cat" key={c.key}>
                  <b>{c.label}</b>
                  <span className="bar"><span className={`f${l}`} style={{ width: `${Math.max(2, s * 100)}%` }} /><i className="tick" style={{ left: `${realMedian(c.key) * 100}%` }} title="Median across all models" /></span>
                  <b className="mono">{s100(s)}</b>
                  <LevelChip level={l} />
                </div>
              );
            })}
          </div>
        </section>

        <section className="sect">
          <h2>How the judges rated the answers</h2>
          <p>The share of ratings at each level. Scores use the mean of all judge votes.</p>
          <div className="stack" role="img" aria-label="Share of ratings by level">
            {levels.filter((l) => m.shares[l - 1] > 0).map((l) => (
              <span key={l} className={`l${l}`} style={{ flex: m.shares[l - 1] }} title={`${LEVELS[l]}: ${pct(m.shares[l - 1])} percent`}>
                {m.shares[l - 1] >= 0.06 ? pct(m.shares[l - 1]) : ""}
              </span>
            ))}
          </div>
          <div className="legend">
            {levels.map((l) => <span key={l}><LevelChip level={l} plain /> {pct(m.shares[l - 1])} percent</span>)}
          </div>
        </section>

        <section className="sect">
          <h2>Data quality</h2>
          <p>Counts recorded by the run for this model. They will change as the run is repeated.</p>
          <div className="tscroll">
            <table className="t">
              <thead><tr><th>Event</th><th>Count</th><th>What it means</th></tr></thead>
              <tbody>
                <tr><td><b>Model refusals</b></td><td className="mono">{m.modelRefusals}</td><td>Answers where the model declined to respond.</td></tr>
                <tr><td><b>Judge refusals</b></td><td className="mono">{m.judgeRefusals}</td><td>Answers where a judge model declined to rate.</td></tr>
                <tr><td><b>Content-filter blocks</b></td><td className="mono">{m.filterBlocks}</td><td>Answers stopped by the cloud provider&rsquo;s content filter.</td></tr>
              </tbody>
            </table>
          </div>
          <p className="mute narrow">Run {REAL_RUN.runId}, rubric {REAL_RUN.rubric}, published {REAL_RUN.publishedAt}.</p>
        </section>
      </div>
    </>
  );
}
