import React, { useState } from "react";
import { PHRASING, SCENARIOS } from "./quiz";
import { createProfile } from "./api";
import { IconChat, IconLock, IconWrite } from "./Icons";

// Steps: welcome -> phrasing quiz -> scenarios -> past messages -> building -> done
const TOTAL = 1 + PHRASING.length + SCENARIOS.length + 1;

export default function Onboarding({ onDone }) {
  const [step, setStep] = useState("welcome");
  const [name, setName] = useState("");
  const [qIndex, setQIndex] = useState(0);
  const [picks, setPicks] = useState([]);
  const [sIndex, setSIndex] = useState(0);
  const [answers, setAnswers] = useState(SCENARIOS.map(() => ""));
  const [samples, setSamples] = useState("");
  const [styleOnly, setStyleOnly] = useState(true);
  const [selected, setSelected] = useState(null);
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState("");

  const progress =
    step === "welcome" ? 0
    : step === "quiz" ? 1 + qIndex
    : step === "scenario" ? 1 + PHRASING.length + sIndex
    : step === "samples" ? TOTAL - 1
    : TOTAL;

  const pick = (option) => {
    if (selected !== null) return;
    setSelected(option.text);
    const q = PHRASING[qIndex];
    setTimeout(() => {
      setPicks((prev) => [
        ...prev.slice(0, qIndex),
        { situation: q.situation, chosen: option.text, traits: option.traits },
      ]);
      setSelected(null);
      if (qIndex + 1 < PHRASING.length) setQIndex(qIndex + 1);
      else setStep("scenario");
    }, 280);
  };

  const back = () => {
    if (step === "quiz") {
      if (qIndex > 0) setQIndex(qIndex - 1);
      else setStep("welcome");
    } else if (step === "scenario") {
      if (sIndex > 0) setSIndex(sIndex - 1);
      else { setStep("quiz"); setQIndex(PHRASING.length - 1); }
    } else if (step === "samples") {
      setStep("scenario");
    }
  };

  const nextScenario = () => {
    if (sIndex + 1 < SCENARIOS.length) setSIndex(sIndex + 1);
    else setStep("samples");
  };

  const build = async () => {
    setStep("building");
    setError("");
    try {
      const p = await createProfile({
        name: name.trim(),
        picks,
        scenarios: SCENARIOS.map((scenario, i) => ({ scenario, answer: answers[i] })),
        samples: samples.split("\n"),
        style_only: styleOnly,
      });
      setProfile(p);
      setStep("done");
    } catch (e) {
      setError(e.message);
      setStep("samples");
    }
  };

  return (
    <div className="onboarding">
      <div className="progress"><div style={{ width: `${(progress / TOTAL) * 100}%` }} /></div>

      {step !== "welcome" && step !== "building" && step !== "done" && (
        <button className="link-btn back" onClick={back}>← Back</button>
      )}

      {step === "welcome" && (
        <div className="ob-step center">
          <div className="hero-mark"><IconChat size={34} /></div>
          <h1>Let's learn how you talk.</h1>
          <p className="lede">
            Answer a few quick questions so your suggestions sound like <em>you</em>, not a robot.
            It takes about two minutes.
          </p>
          <form onSubmit={(e) => { e.preventDefault(); if (name.trim()) setStep("quiz"); }} className="name-form">
            <input
              autoFocus
              className="text-input big"
              placeholder="Your first name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <button className="primary-btn big" disabled={!name.trim()}>Start</button>
          </form>
          <p className="private-note"><IconLock size={14} /> Runs entirely on this computer. Nothing is sent to an AI company.</p>
        </div>
      )}

      {step === "quiz" && (
        <div className="ob-step" key={qIndex}>
          <p className="eyebrow">Question {qIndex + 1} of {PHRASING.length}</p>
          <h2 className="situation">{PHRASING[qIndex].situation}</h2>
          <p className="muted">Which sounds most like you?</p>
          <div className="option-grid">
            {PHRASING[qIndex].options.map((o) => (
              <button
                key={o.text}
                className={`option-card ${selected === o.text ? "chosen" : ""} ${
                  picks[qIndex]?.chosen === o.text && selected === null ? "prev" : ""
                }`}
                onClick={() => pick(o)}
              >
                {o.text}
              </button>
            ))}
          </div>
        </div>
      )}

      {step === "scenario" && (
        <div className="ob-step" key={`s${sIndex}`}>
          <p className="eyebrow">In your own words · {sIndex + 1} of {SCENARIOS.length}</p>
          <h2 className="situation">{SCENARIOS[sIndex]}</h2>
          <textarea
            autoFocus
            className="text-input area"
            placeholder="Type it the way you'd really text it…"
            value={answers[sIndex]}
            onChange={(e) => setAnswers(answers.map((a, i) => (i === sIndex ? e.target.value : a)))}
          />
          <p className="hint">Typing is hard? A family member can fill this in for you, or you can skip it.</p>
          <div className="row-end">
            <button className="ghost-btn" onClick={nextScenario}>Skip</button>
            <button className="primary-btn" onClick={nextScenario} disabled={!answers[sIndex].trim()}>Next</button>
          </div>
        </div>
      )}

      {step === "samples" && (
        <div className="ob-step">
          <p className="eyebrow">Optional · the most accurate option</p>
          <h2 className="situation">Have old messages you wrote?</h2>
          <p className="muted">
            Paste only <em>your own</em> messages, one per line. Messages from before aphasia are
            especially helpful.
          </p>
          <textarea
            className="text-input area tall"
            placeholder={"see you at 6!\nugh mondays\nthanks so much, love you"}
            value={samples}
            onChange={(e) => setSamples(e.target.value)}
          />
          <div className="privacy-choice">
            <label className={styleOnly ? "on" : ""}>
              <input type="radio" checked={styleOnly} onChange={() => setStyleOnly(true)} />
              <span><strong>Learn my style, then forget the messages</strong>
                <small>Most private. Only patterns like length, emoji and favourite words are kept.</small></span>
            </label>
            <label className={!styleOnly ? "on" : ""}>
              <input type="radio" checked={!styleOnly} onChange={() => setStyleOnly(false)} />
              <span><strong>Keep them as examples</strong>
                <small>More accurate. Saved only on this computer.</small></span>
            </label>
          </div>
          <p className="hint"><IconLock size={13} /> Emails, phone numbers, links and addresses are removed automatically.</p>
          {error && <p className="error-text">{error}</p>}
          <div className="row-end">
            <button className="primary-btn" onClick={build}>Build my voice profile</button>
          </div>
        </div>
      )}

      {step === "building" && (
        <div className="ob-step center">
          <div className="spinner" />
          <h2>Learning your voice…</h2>
          <p className="muted">Reading your answers on this device.</p>
        </div>
      )}

      {step === "done" && profile && (
        <div className="ob-step center">
          <div className="hero-mark"><IconWrite size={32} /></div>
          <h1>Here's your voice, {profile.name}.</h1>
          <div className="trait-row">
            {profile.traits.map((t) => <span className="trait" key={t}>{t}</span>)}
          </div>
          <p className="lede">
            Learned from <strong>{profile.example_count}</strong> examples. Every sentence you pick
            teaches it a little more.
          </p>
          {profile.privacy?.imported > 0 && (
            <p className="privacy-summary">
              <IconLock size={13} /> {profile.privacy.style_only
                ? `Learned from ${profile.privacy.imported} pasted messages, then deleted them.`
                : `${profile.privacy.imported} pasted messages saved on this computer only.`}
              {profile.privacy.redacted > 0 && ` Removed personal details from ${profile.privacy.redacted}.`}
            </p>
          )}
          <button className="primary-btn big" onClick={() => onDone(profile)}>Start chatting</button>
        </div>
      )}
    </div>
  );
}
