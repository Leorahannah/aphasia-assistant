import React, { useEffect, useRef, useState } from "react";
import { completeWord, generate, graphQuery, sendFeedback, simplify, transcribe, warmup } from "./api";
import WorldMap, { TYPES } from "./WorldMap";
import Home from "./Home";
import { IconChat, IconHome, IconLock, IconMic, IconRefresh, IconSend, IconSimplify, IconSpeaker,
  IconStop, IconText, IconWorld, IconWrite } from "./Icons";

const TEXT_KEY = "aphasia-chat-large-text";
const readLarge = () => { try { return localStorage.getItem(TEXT_KEY) === "1"; } catch { return false; } };

const FRIEND = "Maya"; // made-up contact for the demo

const clock = () => new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

const speak = (text) => {
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.rate = 0.85; // a little slower is easier to follow
    window.speechSynthesis.speak(u);
  } catch {}
};

function Bold({ text, keys }) {
  if (!keys?.length) return text;
  const re = new RegExp(`(${keys.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(re).map((part, i) => (keys.some((k) => k.toLowerCase() === part.toLowerCase()) ? <b key={i}>{part}</b> : part));
}

function Bubbles({ messages, mine, endRef, simple, onSimplify, memory }) {
  return (
    <div className="wa-thread">
      <div className="wa-daychip">Today</div>
      {messages.map((m, i) => {
        const out = m.role === mine;
        return (
          <div key={i} className={`wa-row ${out ? "out" : "in"}`}>
            <div className="wa-bubble">
              <span className="wa-text">{m.text}</span>
              <span className="wa-meta">{m.time}{out && <span className="ticks">✓✓</span>}</span>
            </div>
            {out && m.keywords && <div className="wa-typed">typed: {m.keywords}</div>}
            {!out && memory?.[i]?.length > 0 && (
              <div className="wa-memory">
                <span className="mem-title">From your world</span>
                {memory[i].map((f, j) => <span key={j} className="mem-fact">{f}</span>)}
              </div>
            )}
            {!out && onSimplify && !simple[i] && (
              <div className="wa-tools">
                <button onClick={() => onSimplify(i, m.text)}><IconSimplify size={14} /> Simplify</button>
                <button onClick={() => speak(m.text)}><IconSpeaker size={14} /> Listen</button>
              </div>
            )}
            {!out && simple?.[i] && (
              <div className="wa-simple">
                {simple[i].loading ? <span className="muted">Making it easier to read…</span> : simple[i].error ? (
                  <span className="error-text">{simple[i].error}</span>
                ) : (
                  <>
                    {simple[i].sentences.map((x, j) => <p key={j}><Bold text={x} keys={simple[i].key_words} /></p>)}
                    <button className="read-btn" onClick={() => speak(simple[i].sentences.join(" "))}><IconSpeaker size={15} /> Read aloud</button>
                  </>
                )}
              </div>
            )}
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
}

function PhoneHeader({ name, sub, color }) {
  return (
    <div className="wa-header">
      <span className="wa-back">‹</span>
      <div className="wa-avatar" style={{ background: color }}>{name[0]}</div>
      <div className="wa-who"><strong>{name}</strong><span>{sub}</span></div>
    </div>
  );
}

export default function Chat({ profile, setProfile, onRecalibrate }) {
  const [messages, setMessages] = useState([]);
  const [friendInput, setFriendInput] = useState("");
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(null); // { keywords, loading, suggestions, meaning, examples, error }
  const [words, setWords] = useState([]);
  const [learned, setLearned] = useState(false);
  const [showWhy, setShowWhy] = useState(false);
  const [mobileView, setMobileView] = useState("me");
  const [tab, setTab] = useState("home");
  const [large, setLarge] = useState(readLarge);
  useEffect(() => {
    document.documentElement.classList.toggle("large-text", large);
    try { localStorage.setItem(TEXT_KEY, large ? "1" : "0"); } catch {}
  }, [large]);
  // General reads the conversation; the fine-tuned model doesn't yet (see README), so it's opt-in.
  const [engine, setEngine] = useState("general");
  const [simple, setSimple] = useState({});
  const [memory, setMemory] = useState({});
  const [mic, setMic] = useState("idle"); // idle | recording | working
  const recorder = useRef(null);
  const friendEnd = useRef(null);
  const meEnd = useRef(null);
  const inputRef = useRef(null);
  const name = profile.name;

  useEffect(() => { warmup(); }, []);
  useEffect(() => {
    friendEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    meEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  // personal word completion: complete the current word, or predict the next one
  useEffect(() => {
    const parts = input.split(/\s+/);
    const current = input.endsWith(" ") ? "" : parts[parts.length - 1];
    const prev = (input.endsWith(" ") ? parts[parts.length - 2] : parts[parts.length - 2]) || "";
    if (!current && !prev) { setWords([]); return; }
    let stale = false; // ignore answers for text that has since changed
    const t = setTimeout(() => completeWord(profile.id, current, prev).then((w) => !stale && setWords(w)), 90);
    return () => { stale = true; clearTimeout(t); };
  }, [input, profile.id]);

  const pickWord = (w) => {
    const base = input.endsWith(" ") || !input ? input : input.replace(/\S+$/, "");
    setInput(`${base}${w} `);
    inputRef.current?.focus();
  };

  const doSimplify = async (i, text) => {
    setSimple((s) => ({ ...s, [i]: { loading: true } }));
    try {
      const r = await simplify(text, FRIEND);
      setSimple((s) => ({ ...s, [i]: r }));
    } catch (e) {
      setSimple((s) => ({ ...s, [i]: { error: e.message } }));
    }
  };

  // Speak instead of type: recorded locally, transcribed locally by Whisper.
  const toggleMic = async () => {
    if (mic === "recording") { recorder.current?.stop(); return; }
    if (mic !== "idle") return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setMic("working");
        try {
          const text = await transcribe(profile.id, new Blob(chunks, { type: rec.mimeType }));
          if (text) setInput((v) => `${v ? v.trim() + " " : ""}${text.replace(/[.!?]+$/, "").toLowerCase()} `);
        } catch (e) {
          setPending({ keywords: "voice", loading: false, error: e.message });
        }
        setMic("idle");
        inputRef.current?.focus();
      };
      recorder.current = rec;
      rec.start();
      setMic("recording");
    } catch {
      setPending({ keywords: "voice", loading: false, error: "Microphone not available. Check your browser's permission." });
    }
  };

  const sendFriend = () => {
    const text = friendInput.trim();
    if (!text) return;
    const index = messages.length;
    setMessages((prev) => [...prev, { role: "friend", text, time: clock() }]);
    setFriendInput("");
    graphQuery(profile.id, text).then((r) => r.facts?.length && setMemory((m) => ({ ...m, [index]: r.facts.slice(0, 2) })));
  };

  const request = async (keywords) => {
    setPending({ keywords, loading: true });
    setShowWhy(false);
    try {
      const data = await generate({
        profile_id: profile.id,
        keywords,
        engine,
        history: messages.slice(-6).map(({ role, text }) => ({ role: role === "me" ? "aphasia" : "friend", text })),
      });
      setPending({ keywords, loading: false, suggestions: data.completions, meaning: data.meaning,
                   examples: data.examples_used, entities: data.entities || [], engine: data.engine });
    } catch (e) {
      setPending({ keywords, loading: false, error: e.message });
    }
  };

  const suggest = () => {
    const keywords = input.trim();
    if (!keywords || pending?.loading) return;
    request(keywords);
    setInput("");
  };

  const pick = async (suggestion) => {
    const { keywords, suggestions } = pending;
    setMessages((prev) => [...prev, { role: "me", text: suggestion, keywords, time: clock() }]);
    setPending(null);
    try {
      const updated = await sendFeedback({
        profile_id: profile.id, chosen: suggestion, keywords,
        rejected: suggestions.filter((s) => s !== suggestion),
        context: messages.filter((m) => m.role === "friend").slice(-1)[0]?.text || "",
      });
      setProfile((p) => ({ ...p, example_count: updated.example_count }));
      setLearned(true);
      setTimeout(() => setLearned(false), 1800);
    } catch {}
  };

  return (
    <div className="chat-screen">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark"><IconChat size={22} /></div>
          <div>
            <h1>Aphasia Chat</h1>
            <p>A few words in. Your voice out.</p>
          </div>
        </div>
        <div className="top-actions">
        <button className={`text-size ${large ? "on" : ""}`} onClick={() => setLarge(!large)}
                aria-pressed={large} title="Larger text"><IconText size={20} /> {large ? "Normal text" : "Larger text"}</button>
        <div className={`voice-chip ${learned ? "pulse" : ""}`}>
          <div className="avatar">{name[0]?.toUpperCase()}</div>
          <div className="voice-meta">
            <strong>{name}'s voice</strong>
            <span>{learned ? "Learned from that ✓" : `${profile.example_count} examples · ${profile.traits.slice(0, 2).join(", ")}`}</span>
          </div>
          <button className="link-btn small" onClick={onRecalibrate} title="Redo calibration">Retrain</button>
        </div>
        </div>
      </header>

      <nav className="tabs">
        <button className={tab === "home" ? "on" : ""} onClick={() => setTab("home")}><IconHome size={18} /> Home</button>
        <button className={tab === "chat" ? "on" : ""} onClick={() => setTab("chat")}><IconChat size={18} /> Conversations</button>
        <button className={tab === "world" ? "on" : ""} onClick={() => setTab("world")}>
          <IconWorld size={18} /> Your world <span className="count">{profile.ontology?.length || 0}</span>
        </button>
        {profile.personal_model && tab === "chat" && (
          <div className="engine-switch" title="Which model writes the suggestions">
            <span>Model:</span>
            <button className={engine === "general" ? "on" : ""} onClick={() => setEngine("general")}>Conversation-aware</button>
            <button className={engine === "personal" ? "on" : ""} onClick={() => setEngine("personal")}>Fine-tuned (experimental)</button>
          </div>
        )}
      </nav>

      {tab === "home" ? <Home profile={profile} setProfile={setProfile} go={setTab} />
        : tab === "world" ? <WorldMap profile={profile} setProfile={setProfile} /> : (<>
      <div className="view-switch">
        <button className={mobileView === "friend" ? "on" : ""} onClick={() => setMobileView("friend")}>{FRIEND}'s phone</button>
        <button className={mobileView === "me" ? "on" : ""} onClick={() => setMobileView("me")}>{name}'s phone</button>
      </div>

      <div className="stage">
        {/* ---------- the friend's ordinary phone ---------- */}
        <section className={`phone-wrap ${mobileView === "friend" ? "show" : ""}`}>
          <p className="phone-label">{FRIEND} · regular texting</p>
          <div className="phone">
            <PhoneHeader name={name} sub="online" color="#0f6660" />
            <Bubbles messages={messages} mine="friend" endRef={friendEnd} simple={{}} />
            <div className="wa-composer">
              <input
                className="wa-input"
                placeholder="Message"
                value={friendInput}
                onChange={(e) => setFriendInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && sendFriend()}
              />
              <button className="wa-send" onClick={sendFriend} disabled={!friendInput.trim()} aria-label="Send"><IconSend size={20} /></button>
            </div>
          </div>
        </section>

        {/* ---------- the person with aphasia, with the AI keyboard ---------- */}
        <section className={`phone-wrap ${mobileView === "me" ? "show" : ""}`}>
          <p className="phone-label accent">{name} · with the aphasia keyboard</p>
          <div className="phone">
            <PhoneHeader name={FRIEND} sub="online" color="#e8833a" />
            <Bubbles messages={messages} mine="me" endRef={meEnd} simple={simple} onSimplify={doSimplify} memory={memory} />

            {pending && (
              <div className="kb-panel">
                <div className="kb-head">
                  <span className="kb-title"><IconWrite size={15} /> In your voice{pending.engine === "personal" && <em> · personal model</em>}</span>
                  <button className="link-btn small" onClick={() => setPending(null)}>Cancel</button>
                </div>
                <div className="keyword-tags">
                  {pending.keywords.split(/\s+/).map((k, i) => <span key={i} className="kw">{k}</span>)}
                </div>

                {pending.loading && (
                  <>
                    <p className="kb-label">Writing like {name}…</p>
                    {[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ animationDelay: `${i * 0.15}s` }} />)}
                  </>
                )}

                {pending.error && (
                  <div className="error-box">
                    <p>{pending.error}</p>
                    <button className="ghost-btn" onClick={() => request(pending.keywords)}>Try again</button>
                  </div>
                )}

                {pending.suggestions && (
                  <>
                    {pending.meaning && <p className="meaning">Understood as: “{pending.meaning}”</p>}
                    {pending.entities?.length > 0 && (
                      <p className="from-world">From your world: {pending.entities.map((e) => (
                        <span key={e.key} className="world-chip" style={{ borderColor: TYPES[e.type]?.color }}>
                          {TYPES[e.type]?.icon} {e.name}</span>))}</p>
                    )}
                    {pending.suggestions.map((s, i) => (
                      <button key={i} className="kb-option" onClick={() => pick(s)}>{s}</button>
                    ))}
                    <div className="kb-foot">
                      {pending.examples?.length > 0 && (
                        <button className="why-toggle" onClick={() => setShowWhy(!showWhy)}>
                          Why these? {showWhy ? "▴" : "▾"}
                        </button>
                      )}
                      <button className="ghost-btn small" onClick={() => request(pending.keywords)}><IconRefresh size={14} /> None of these</button>
                    </div>
                    {showWhy && (
                      <div className="why">
                        {pending.examples.map((e, i) => <span key={i} className="why-chip">“{e}”</span>)}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            <div className="kb-strip">
              {(words.length ? words : [{ w: "" }, { w: "" }, { w: "" }]).slice(0, 3).map((w, i) => (
                <button key={i} disabled={!w.w} onClick={() => pickWord(w.w)} className={w.personal ? "personal" : ""}>
                  {w.entity && <span className="ent">{TYPES[w.entity]?.icon}</span>}{w.w}
                  {w.personal && !w.entity && <i title="A word you use" />}
                </button>
              ))}
            </div>
            <div className="wa-composer">
              <input
                ref={inputRef}
                className="wa-input"
                placeholder={mic === "recording" ? "Listening…" : mic === "working" ? "Writing down what you said…" : "Type or say a few words…"}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && suggest()}
              />
              <button className={`wa-mic ${mic}`} onClick={toggleMic} aria-label="Speak"
                      title={mic === "recording" ? "Tap to stop" : "Speak instead of typing"}>
                {mic === "working" ? "…" : mic === "recording" ? <IconStop size={18} /> : <IconMic size={20} />}
              </button>
              <button className="wa-send magic" onClick={suggest} disabled={!input.trim() || pending?.loading} aria-label="Suggest sentences"><IconWrite size={19} /></button>
            </div>
          </div>
        </section>
      </div>

      </>)}
      <p className="private-note"><IconLock size={14} /> Private by design. Runs on this computer with local AI models.</p>
    </div>
  );
}
