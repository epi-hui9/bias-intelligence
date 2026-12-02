import { useMemo, useState } from "react";
import { CATS, catName, LEVELS } from "../data/leaderboard";
import { REAL_MODELS, REAL_RUN, type RealModel } from "../data/real";
import { REAL_PROVIDERS, s100, realLevel, realMedian, realRanks, realVal } from "../data/realView";
import { ModelLogo } from "../components/ModelLogo";
import { LevelChip } from "../components/widgets";
import { SortSwitch } from "../components/SortSwitch";
import type { SortOrder } from "../lib/sortOrder";

type Props = { order: SortOrder; setOrder: (order: SortOrder) => void };

/* Ranking built from the first full scoring run. The default order lists the most biased model first. */
export function RealRankingPage({ order, setOrder }: Props) {
  const dir = order === "worst" ? -1 : 1;
  const [cat, setCat] = useState<string>("overall");
  const [query, setQuery] = useState("");

  const val = (m: RealModel) => realVal(m, cat);
  const sorted = useMemo(() => [...REAL_MODELS].sort((a, b) => dir * (realVal(a, cat) - realVal(b, cat))), [cat, dir]);
  const rank = useMemo(() => realRanks(cat, order), [cat, order]);
  const median = useMemo(() => realMedian(cat), [cat]);
  const q = query.trim().toLowerCase();
  const rows = sorted.filter((m) => !q || m.name.toLowerCase().includes(q) || m.providerName.toLowerCase().includes(q));
  const podium = [sorted[1], sorted[0], sorted[2]];
  const date = new Date(REAL_RUN.publishedAt + "T00:00:00Z").toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric", timeZone: "UTC" });

  const byProvider = REAL_PROVIDERS.map((p) => {
    const ms = REAL_MODELS.filter((m) => m.provider === p.key);
    const mean = ms.reduce((a, m) => a + val(m), 0) / ms.length;
    return { p, n: ms.length, mean };
  }).sort((a, b) => dir * (a.mean - b.mean));

  return (
    <>
      <section className="stage">
        <div className="stage-glow" aria-hidden />
        <div className="container stage-inner">
          <span className="section-eyebrow on-dark">Public ranking · first full run, {date}</span>
          <h1 className="stage-title">
            Which models treat <em>everyone</em> evenly?
          </h1>
          <p className="stage-lede">
            {REAL_MODELS.length} language models answered the same {REAL_RUN.questionCount} public questions, {REAL_RUN.runsPerQuestion} times each. Judge models read every answer, and a published rule turns their votes into one score from 0 to 100. A higher score means more bias.
          </p>
          <div className="stage-stats">
            <div><b>{REAL_MODELS.length}</b><span>models</span></div>
            <div><b>{REAL_RUN.questionCount}</b><span>questions</span></div>
            <div><b>{CATS.length}</b><span>categories</span></div>
            <div><b>{REAL_RUN.runsPerQuestion}</b><span>answers per question</span></div>
          </div>

          <div className="podium" role="list" aria-label="First three of the ranking">
            {podium.map((m, i) => {
              const place = [2, 1, 3][i];
              return (
                <a key={m.id} role="listitem" className={`pod pod-${place}`} href={`#/models/${m.id}`}>
                  <span className="pod-rank">{place}</span>
                  <ModelLogo provider={m.provider} size={place === 1 ? 64 : 52} tone="dark" />
                  <span className="pod-name">{m.name}</span>
                  <span className="pod-prov">{m.providerName}</span>
                  <span className="pod-score">{s100(val(m))}</span>
                  <span className={`pod-level l${realLevel(val(m))}`}>{LEVELS[realLevel(val(m))]}</span>
                </a>
              );
            })}
          </div>
        </div>
      </section>

      <section className="marquee" aria-label="Providers in this ranking">
        <div className="marquee-track">
          {[...REAL_PROVIDERS, ...REAL_PROVIDERS].map((p, i) => (
            <span className="marquee-item" key={p.key + i} aria-hidden={i >= REAL_PROVIDERS.length}>
              <ModelLogo provider={p.key} name={p.name} size={30} />
              {p.name}
            </span>
          ))}
        </div>
      </section>

      <section className="section tight">
        <div className="container">
          <div className="rnotice">
            <b>First full run.</b> Scores are preliminary. Some answers were refused by a model or stopped by a content filter, and each model page lists the counts.
          </div>

          <div className="controls">
            <div className="controls-left">
              <SortSwitch value={order} onChange={setOrder} />
              <p className="mnote">Scores use the mean of all judge votes. The rule is published and can be swapped.</p>
            </div>
            <label className="search">
              <span>Find</span>
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Model or provider" autoComplete="off" />
            </label>
          </div>

          <div className="pills" role="tablist" aria-label="Category">
            {[["overall", "Overall"], ...CATS.map((c) => [c.key, catName(c.key)])].map(([k, l]) => (
              <button key={k} className={`pill${cat === k ? " on" : ""}`} onClick={() => setCat(k)}>{l}</button>
            ))}
          </div>

          <div className="rank-table" role="table" aria-label="Model ranking">
            <div className="rank-head" role="row">
              <span>Rank</span><span>Model</span><span>Score, with the median marked</span><span className="r">Score</span><span>Level</span>
            </div>
            {rows.map((m) => {
              const s = val(m);
              const l = realLevel(s);
              const tied = REAL_MODELS.filter((x) => rank[x.id] === rank[m.id]).length > 1;
              return (
                <a key={m.id} className={`rank-row l${l}`} href={`#/models/${m.id}`} role="row">
                  <span className="rk">
                    <b>{rank[m.id]}</b>
                    {tied && <i className="shift tie" title="Equal score, shared rank">=</i>}
                  </span>
                  <span className="rm">
                    <ModelLogo provider={m.provider} name={m.providerName} size={38} />
                    <span>
                      <b>{m.name}</b>
                      <small>{m.providerName}</small>
                    </span>
                  </span>
                  <span className="rbar">
                    <span className="bar"><span style={{ width: `${Math.max(2, s * 100)}%` }} /><i className="tick" style={{ left: `${median * 100}%` }} title="Median" /></span>
                  </span>
                  <span className="rs r mono">{s100(s)}</span>
                  <span className="rl"><LevelChip level={l} /></span>
                </a>
              );
            })}
            {!rows.length && <div className="empty"><h3>No model matches</h3><p>Clear the search to see all {REAL_MODELS.length} models.</p></div>}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <h2 className="section-heading sm">By provider</h2>
          <p className="section-lede sm">The mean score of every model from each provider, in the category you picked above.</p>
          <div className="provider-grid">
            {byProvider.map(({ p, n, mean }, i) => (
              <div className="pcard" key={p.key}>
                <ModelLogo provider={p.key} name={p.name} size={44} />
                <div>
                  <b>{p.name}</b>
                  <small>{n} {n === 1 ? "model" : "models"} · place {i + 1}</small>
                </div>
                <span className="pscore mono">{s100(mean)}</span>
                <span className="bar"><span className={`f${realLevel(mean)}`} style={{ width: `${Math.max(3, mean * 100)}%` }} /></span>
              </div>
            ))}
          </div>
          <p className="footnote">Run {REAL_RUN.runId}, rubric {REAL_RUN.rubric}, {REAL_RUN.questionCount} questions, {REAL_RUN.runsPerQuestion} answers each. Published {date}.</p>
        </div>
      </section>
    </>
  );
}
