import React, { useEffect, useMemo, useRef, useState } from "react";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation } from "d3-force";
import { API, addToWorld, graphQuery, removeFromWorld } from "./api";

export const TYPES = {
  person: { color: "#0f6660", icon: "👤", label: "People" },
  pet: { color: "#a3461f", icon: "🐾", label: "Pets" },
  place: { color: "#5b7a2a", icon: "📍", label: "Places" },
  organization: { color: "#3d5a80", icon: "🏛️", label: "Groups & work" },
  activity: { color: "#8a3b6b", icon: "⭐", label: "Things you do" },
  topic: { color: "#8c8279", icon: "", label: "Topics" },
};

const W = 640, H = 460;
const idOf = (end) => end?.id ?? end;

// "Your world": an interactive web of the people and things in someone's life.
export default function WorldMap({ profile, setProfile }) {
  const graph = profile.graph;
  const world = useMemo(() => profile.ontology || [], [profile.ontology]);
  const [, setTick] = useState(0);
  const [selected, setSelected] = useState(null);
  const [hover, setHover] = useState(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: "", type: "person", relation: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [answer, setAnswer] = useState(null);
  const sim = useRef(null);
  const nodesRef = useRef([]);
  const linksRef = useRef([]);
  const drag = useRef(null);
  const svgRef = useRef(null);

  const radius = (n) => (n.type === "me" ? 30 : n.type === "topic" ? 7 : 12 + Math.min(14, Math.sqrt(n.mentions || 1) * 1.6));

  // physics layout: "me" pinned in the centre, everything else finds its place
  useEffect(() => {
    if (!graph) return undefined;
    const prev = Object.fromEntries(nodesRef.current.map((n) => [n.id, n]));
    const nodes = graph.nodes.map((n) => ({ ...n, ...(prev[n.id] && { x: prev[n.id].x, y: prev[n.id].y }) }));
    const me = nodes.find((n) => n.id === "me");
    if (me) { me.fx = W / 2; me.fy = H / 2; }
    const links = graph.edges.map((e) => ({ ...e }));
    nodesRef.current = nodes;
    linksRef.current = links;
    sim.current?.stop();
    sim.current = forceSimulation(nodes)
      .force("link", forceLink(links).id((d) => d.id)
        .distance((l) => (idOf(l.source) === "me" ? 150 : 70)).strength(0.5))
      .force("charge", forceManyBody().strength(-260))
      .force("collide", forceCollide().radius((d) => radius(d) + 18))
      .force("center", forceCenter(W / 2, H / 2))
      .on("tick", () => {
        nodes.forEach((n) => {   // keep every node (and its label) inside the frame
          n.x = Math.max(50, Math.min(W - 50, n.x));
          n.y = Math.max(30, Math.min(H - 40, n.y));
        });
        setTick((t) => t + 1);
      });
    return () => sim.current?.stop();
  }, [graph]);

  const focus = selected || hover;
  const lit = useMemo(() => {
    if (answer?.nodes?.length) return new Set(answer.nodes);
    if (!focus) return null;
    const s = new Set([focus]);
    linksRef.current.forEach((l) => {
      if (idOf(l.source) === focus) s.add(idOf(l.target));
      if (idOf(l.target) === focus) s.add(idOf(l.source));
    });
    return s;
  }, [focus, answer]);

  const point = (e) => {
    const r = svgRef.current.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };
  const startDrag = (n) => {
    if (n.id === "me") return;
    drag.current = n;
    sim.current.alphaTarget(0.25).restart();
  };
  const moveDrag = (e) => {
    if (!drag.current) return;
    const p = point(e);
    drag.current.fx = p.x;
    drag.current.fy = p.y;
  };
  const endDrag = () => {
    if (!drag.current) return;
    drag.current.fx = drag.current.fy = null;
    drag.current = null;
    sim.current.alphaTarget(0);
  };

  const ask = async (e) => {
    e.preventDefault();
    if (!q.trim()) { setAnswer(null); return; }
    setAnswer(await graphQuery(profile.id, q));
    setSelected(null);
  };

  const save = async (e) => {
    e.preventDefault();
    if (!form.name.trim()) return;
    setBusy(true);
    try {
      const p = await addToWorld(profile.id, form);
      setProfile((old) => ({ ...old, ontology: p.ontology, graph: p.graph }));
      setForm({ name: "", type: "person", relation: "", note: "" });
      setAdding(false);
    } finally { setBusy(false); }
  };

  const remove = async (key) => {
    const p = await removeFromWorld(profile.id, key);
    setProfile((old) => ({ ...old, ontology: p.ontology, graph: p.graph }));
    setSelected(null);
  };

  const byId = Object.fromEntries(nodesRef.current.map((n) => [n.id, n]));
  const sel = selected && byId[selected];
  const selEntity = sel && world.find((e) => e.key === sel.id);
  const selLinks = sel ? linksRef.current.filter((l) => idOf(l.source) !== "me"
    && (idOf(l.source) === sel.id || idOf(l.target) === sel.id)) : [];
  const empty = !graph?.nodes || graph.nodes.length <= 1;

  return (
    <div className="world">
      <div className="world-intro">
        <div>
          <h2>{profile.name}'s world</h2>
          <p>The people, pets and places that matter to you, and how they connect, learned from your writing.
            It's used during conversations to find names and details when words are hard to reach.
            <strong> Stored only on this computer.</strong></p>
        </div>
        <div className="world-actions">
          {!empty && <a className="ghost-btn" href={`${API}/graph/export.cypher?profile_id=${profile.id}`}>Export to Neo4j</a>}
          <button className="primary-btn" onClick={() => { setAdding(true); setSelected(null); }}>+ Add</button>
        </div>
      </div>

      <form className="world-ask" onSubmit={ask}>
        <input className="text-input" placeholder="Ask your world… e.g. park, sushi, mom" value={q}
               onChange={(e) => { setQ(e.target.value); if (!e.target.value) setAnswer(null); }} />
        <button className="ghost-btn">Search</button>
      </form>
      {answer && (
        <div className="world-answer">
          {answer.facts.length ? answer.facts.map((f, i) => <p key={i}>{f}</p>) : <p className="muted">Nothing connected to that yet.</p>}
        </div>
      )}

      <div className="world-body">
        <svg ref={svgRef} className="world-map" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Map of your world"
             onPointerMove={moveDrag} onPointerUp={endDrag} onPointerLeave={endDrag}
             onClick={(e) => e.target === svgRef.current && setSelected(null)}>
          {linksRef.current.map((l, i) => {
            const a = l.source, b = l.target;
            if (a?.x == null || b?.x == null) return null;
            const on = lit && lit.has(a.id) && lit.has(b.id);
            const dim = lit && !on;
            return (
              <g key={i}>
                <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={on ? "#5b5148" : "#cbbfae"}
                      strokeWidth={Math.min(4, 1 + Math.log2(1 + (l.weight || 1)) / 2)} opacity={dim ? 0.25 : 1}
                      strokeDasharray={l.label === "often with" ? "3 4" : undefined} />
                {on && focus && (
                  <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 4} className="edge-label" textAnchor="middle">
                    {l.label}{l.weight ? ` · ${l.weight}` : ""}
                  </text>
                )}
              </g>
            );
          })}
          {nodesRef.current.map((n) => {
            if (n.x == null) return null;
            const t = TYPES[n.type];
            const dim = lit && !lit.has(n.id);
            const r = radius(n);
            return (
              <g key={n.id} className={`gnode ${n.type} ${selected === n.id ? "on" : ""}`} opacity={dim ? 0.3 : 1}
                 transform={`translate(${n.x},${n.y})`}
                 onPointerDown={() => startDrag(n)} onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(null)}
                 onClick={(e) => { e.stopPropagation(); if (n.id !== "me") { setSelected(n.id); setAdding(false); setAnswer(null); } }}>
                <circle r={r} fill={n.type === "me" ? "#0f6660" : n.type === "topic" ? "#efe7dc" : "#fffdf9"}
                        stroke={n.type === "me" ? "#0b4f4a" : t?.color || "#8c8279"} strokeWidth={selected === n.id ? 4 : 2.5} />
                {n.type !== "me" && n.type !== "topic" && <text className="gicon" y="5" textAnchor="middle">{t?.icon}</text>}
                <text className={`glabel ${n.type === "me" ? "me" : n.type === "topic" ? "topic" : ""}`}
                      y={n.type === "me" ? 5 : r + 16} textAnchor="middle">{n.label}</text>
              </g>
            );
          })}
          {empty && (
            <text x={W / 2} y={H / 2 + 70} textAnchor="middle" className="empty-map">
              Add your messages on Home and your world appears here.
            </text>
          )}
        </svg>

        <aside className="world-side">
          {adding ? (
            <form className="world-card" onSubmit={save}>
              <h3>Add to your world</h3>
              <input className="text-input" placeholder="Name, e.g. Maya" value={form.name}
                     onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus />
              <select className="text-input" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
                {Object.entries(TYPES).filter(([k]) => k !== "topic").map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
              </select>
              <input className="text-input" placeholder="Who/what is it? e.g. best friend" value={form.relation}
                     onChange={(e) => setForm({ ...form, relation: e.target.value })} />
              <textarea className="text-input area" placeholder="Anything helpful, e.g. lives in Toronto, loves sushi"
                        value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
              <p className="hint">A family member or therapist can fill this in too.</p>
              <div className="row-end">
                <button type="button" className="ghost-btn" onClick={() => setAdding(false)}>Cancel</button>
                <button className="primary-btn" disabled={busy || !form.name.trim()}>Save</button>
              </div>
            </form>
          ) : sel ? (
            <div className="world-card">
              <div className="world-card-head">
                <span className="big-icon" style={{ borderColor: TYPES[sel.type]?.color }}>{TYPES[sel.type]?.icon || "#"}</span>
                <div>
                  <h3>{sel.label}</h3>
                  <p className="muted">{sel.relation || TYPES[sel.type]?.label}</p>
                </div>
              </div>
              {sel.note && <p>{sel.note}</p>}
              {sel.mentions > 0 && <p className="muted">In <b>{sel.mentions}</b> of your messages</p>}
              {selLinks.length > 0 && (
                <ul className="conn-list">
                  {selLinks.map((l, i) => {
                    const other = idOf(l.source) === sel.id ? l.target : l.source;
                    return <li key={i}><span>{l.label}</span> <b>{other.label}</b> <em>{l.weight}×</em></li>;
                  })}
                </ul>
              )}
              {selEntity && (
                <div className="row-end">
                  <button className="ghost-btn" onClick={() => remove(sel.id)}>Remove</button>
                </div>
              )}
            </div>
          ) : (
            <div className="world-card legend">
              <h3>How it helps</h3>
              <p className="muted">When someone asks <b>“how's {world.find((e) => e.type === "pet")?.name || "your dog"}?”</b>, the
                assistant looks up what's connected and suggests replies with the right names and details.</p>
              {Object.entries(TYPES).map(([k, v]) => {
                const n = (graph?.nodes || []).filter((e) => e.type === k).length;
                return n ? <p key={k} className="legend-row"><span className="dot" style={{ borderColor: v.color }} /> {v.label} <b>{n}</b></p> : null;
              })}
              <p className="hint">Drag to rearrange. Tap anything to see its connections. Numbers show how many of your
                messages support a connection.</p>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
