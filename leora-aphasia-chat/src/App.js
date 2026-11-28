import React, { useEffect, useState } from "react";
import "./App.css";
import Onboarding from "./Onboarding";
import Chat from "./Chat";
import { getProfile, storedProfileId, storeProfileId } from "./api";

function App() {
  const [profile, setProfile] = useState(null);
  const [checking, setChecking] = useState(true);

  // Re-open a saved profile if this browser has one
  useEffect(() => {
    const id = storedProfileId();
    if (!id) return setChecking(false);
    getProfile(id)
      .then(setProfile)
      .catch((e) => e.message === "not found" && storeProfileId(null))
      .finally(() => setChecking(false));
  }, []);

  const finish = (p) => { storeProfileId(p.id); setProfile(p); };
  const recalibrate = () => { storeProfileId(null); setProfile(null); };

  return (
    <div className="App">
      <div className="panel">
        {checking ? null : profile ? (
          <Chat profile={profile} setProfile={setProfile} onRecalibrate={recalibrate} />
        ) : (
          <Onboarding onDone={finish} />
        )}
      </div>
    </div>
  );
}

export default App;
