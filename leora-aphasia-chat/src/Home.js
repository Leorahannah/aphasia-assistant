import React, { useEffect, useRef, useState } from "react";
import { importSources, modelStatus } from "./api";
import { IconChat, IconLock, IconUpload, IconWorld } from "./Icons";

const SYSTEMS = [
  { key: "base", label: "Plain Qwen 4B" },
  { key: "app", label: "General 8B + prompt" },
  { key: "finetuned", label: "Personal v1" },
  { key: "robust", label: "Personal v1" },
  { key: "v2_1200", label: "Personal v2 (active)" },
];

// One measure, one small chart: horizontal bars, the personal model highlighted.
function MetricBars({ title, note, rows, format, max }) {
  return (
    <figure className="metric">
      <figcaption><strong>{title}</strong><span>{note}</span></figcaption>
      {rows.map((r) => (
        <div key={r.key} className={`bar-row ${r.highlight ? "hl" : ""}`}
             title={`${r.label}: ${format(r.value)}`}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track"><span className="bar" style={{ width: `${(r.value / max) * 100}%` }} /></span>
          <span className="bar-value">{format(r.value)}</span>
        </div>
      ))}
    </figure>
  );
}

export default function Home({ profile, setProfile, go }) {
  const [status, setStatus] = useState(null);
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);
  const fileRef = useRef(null);
  const sources = profile.sources || [];

  useEffect(() => { modelStatus().then(setStatus).catch(() => {}); }, []);

  const upload = async (files) => {
    if (!files?.length) return;
    setBusy(true);
    setError("");
    try {
      const r = await importSources(profile.id, files, keep);
      setProfile((p) => ({ ...p, ...r.profile }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const totalKept = sources.reduce((a, s) => a + s.kept, 0) + (profile.privacy?.imported && !sources.length ? profile.privacy.imported : 0);
  const redacted = profile.privacy?.redacted || 0;
  const evalSets = status?.eval || {};
  const clean = evalSets.heldout || {};
  const errors = evalSets.heldout_errors || {};
  const longer = status?.eval_longer || {};
  const rowsFor = (set, metric) => SYSTEMS.filter((s) => set[s.key] && !(s.key === "robust" && set.finetuned)).map((s) => ({
    key: s.key, label: s.label, value: set[s.key][metric], highlight: s.key === "v2_1200",
  }));
  const pct = (v) => `${Math.round(v * 100)}%`;

  const steps = [
    { n: sources.length || "–", label: "Sources", sub: "files you added" },
    { n: totalKept ? totalKept.toLocaleString() : "–", label: "Messages", sub: `${redacted} personal details removed` },
    { n: profile.traits?.length || 0, label: "Style traits", sub: profile.traits?.slice(0, 2).join(", ") },
    { n: profile.ontology?.length || 0, label: "Your world", sub: "people, pets, places" },
    { n: status?.train_examples ? status.train_examples.toLocaleString() : "–", label: "Training examples", sub: "keywords → your message" },
    { n: status?.available ? `${status.adapter_mb} MB` : "–", label: "Personal model", sub: "LoRA on Qwen 3 4B" },
  ];

  return (
    <div className="home">
      <section className="home-hero">
        <div>
          <h2>Hi {profile.name}</h2>
          <p>Your assistant learns from your own writing, entirely on this computer. Add more writing to make it sound
            more like you.</p>
        </div>
        <div className="hero-actions">
          <button className="primary-btn" onClick={() => go("chat")}><IconChat size={18} /> Open conversations</button>
          <button className="ghost-btn" onClick={() => go("world")}><IconWorld size={18} /> Your world</button>
        </div>
      </section>

      <section className="pipeline" aria-label="How your data becomes your model">
        {steps.map((s, i) => (
          <React.Fragment key={s.label}>
            <div className="pipe-step">
              <span className="pipe-n">{s.n}</span>
              <span className="pipe-label">{s.label}</span>
              <span className="pipe-sub">{s.sub}</span>
            </div>
            {i < steps.length - 1 && <span className="pipe-arrow">→</span>}
          </React.Fragment>
        ))}
      </section>

      <div className="home-grid">
        <section className="home-card">
          <h3>Your writing</h3>
          <div
            className={`dropzone ${drag ? "drag" : ""} ${busy ? "busy" : ""}`}
            onClick={() => !busy && fileRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
          >
            <input ref={fileRef} type="file" multiple hidden accept=".txt,.jsonl,.json,.csv,.eml"
                   onChange={(e) => upload(e.target.files)} />
            {busy ? <><div className="spinner small" /> Reading your writing…</> : (
              <>
                <IconUpload size={22} /><strong>Drop files here or click to add</strong>
                <span>Texts (.txt), WhatsApp exports, emails (.eml), datasets (.jsonl, .csv)</span>
              </>
            )}
          </div>
          <label className="keep-toggle">
            <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
            Keep messages as searchable examples <small>(otherwise only patterns are kept)</small>
          </label>
          {error && <p className="error-text">{error}</p>}
          {sources.length > 0 && (
            <ul className="source-list">
              {sources.map((s, i) => (
                <li key={i}>
                  <span className="src-kind">{{ whatsapp: "WhatsApp", email: "Email", dataset: "Dataset", spreadsheet: "CSV" }[s.kind] || "Text"}</span>
                  <span className="src-name">{s.file}</span>
                  <span className="src-meta">{s.kept.toLocaleString()} messages{s.redacted ? ` · ${s.redacted} redacted` : ""}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="hint"><IconLock size={13} /> Only your own messages are used. Emails, phone numbers, links and addresses are removed first.</p>
        </section>

        <section className="home-card">
          <h3>Your personal model</h3>
          {status?.available ? (
            <>
              <p className="model-line">
                <b>Qwen 3 4B</b> fine-tuned with LoRA on <b>{status.train_examples.toLocaleString()}</b>
                {status.adapter === "v2"
                  ? <> exercises from <b>8,000</b> of your sentences, each stripped to a few keywords, a third with
                      <b> simulated aphasia word errors</b></>
                  : <> examples of your messages</>}.
                Tested on <b>{status.heldout}</b> messages it never saw.
              </p>
              {clean.finetuned && (
                <div className="metrics">
                  <MetricBars title="Meaning" note="closest of 3 suggestions vs. what you really wrote"
                              rows={rowsFor(clean, "meaning_best")} format={(v) => v.toFixed(2)} max={1} />
                  <MetricBars title="Sounds like you" note="style habits matched"
                              rows={rowsFor(clean, "style_best")} format={pct} max={1} />
                  <MetricBars title="Speed" note="seconds for 3 suggestions (shorter is better)"
                              rows={rowsFor(clean, "secs")} format={(v) => `${v.toFixed(1)}s`}
                              max={Math.max(...rowsFor(clean, "secs").map((r) => r.value))} />
                </div>
              )}
              {longer.v2_1200 && (
                <MetricBars title="Just repeats your keywords" note="share of suggestions that echo the keywords back (lower is better)"
                            rows={rowsFor(longer, "echo")} format={pct} max={Math.max(0.2, ...rowsFor(longer, "echo").map((r) => r.value))} />
              )}
              {errors.finetuned && (
                <MetricBars title="With aphasia-style word errors" note="meaning when keywords contain errors (e.g. dinnr, cat→dog)"
                            rows={rowsFor(errors, "meaning_best")} format={(v) => v.toFixed(2)} max={1} />
              )}
            </>
          ) : (
            <p className="muted">No personal model yet. Add a few hundred of your messages, then train one.</p>
          )}
        </section>
      </div>
    </div>
  );
}
