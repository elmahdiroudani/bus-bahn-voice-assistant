// Bus & Bahn Hotline demo client. Uses livekit-client (global `LivekitClient`).
// All text is inserted with textContent; nothing from the network is parsed as HTML.
"use strict";

(function () {
  const LK = window.LivekitClient;
  const AGENT_JOIN_TIMEOUT_MS = 20000;
  const els = {
    tenant: document.getElementById("tenant"),
    start: document.getElementById("start"),
    stop: document.getElementById("stop"),
    unmute: document.getElementById("unmute-audio"),
    status: document.getElementById("status"),
    transcript: document.getElementById("transcript"),
  };

  const AGENT_STATES = {
    initializing: "Assistent wird gestartet …",
    listening: "Assistent hört zu.",
    thinking: "Assistent denkt nach …",
    speaking: "Assistent spricht.",
  };

  const ERRORS = {
    voice_not_configured:
      "Sprachdienst ist nicht konfiguriert (LiveKit-Zugangsdaten fehlen auf dem Server).",
    unknown_tenant: "Unbekanntes Verkehrsunternehmen.",
    agent_timeout:
      "Der Assistent ist nicht erreichbar. Läuft der Voice-Worker (uv run python -m bus_bahn_hotline.voice.worker dev)?",
    agent_left: "Der Assistent hat das Gespräch beendet.",
    NotAllowedError: "Mikrofonzugriff wurde verweigert. Bitte im Browser erlauben.",
    NotFoundError: "Kein Mikrofon gefunden.",
    NotReadableError: "Das Mikrofon wird gerade von einer anderen Anwendung verwendet.",
  };

  let room = null;
  let agentTimer = null;
  let endReason = null;
  const segments = new Map(); // segment id -> <li>

  function setStatus(text) {
    els.status.textContent = text;
  }

  function setRunning(running) {
    els.start.hidden = running;
    els.stop.hidden = !running;
    els.tenant.disabled = running;
    els.start.disabled = running;
  }

  function clearAgentTimer() {
    if (agentTimer !== null) {
      clearTimeout(agentTimer);
      agentTimer = null;
    }
  }

  async function endSession(reasonKey) {
    clearAgentTimer();
    endReason = reasonKey ? ERRORS[reasonKey] : null;
    const current = room;
    room = null;
    try {
      if (current) await current.disconnect();
    } finally {
      setRunning(false);
      setStatus(endReason || "Gespräch beendet.");
    }
  }

  function upsertLine(segmentId, speaker, text, isFinal) {
    let li = segments.get(segmentId);
    if (!li) {
      li = document.createElement("li");
      const who = document.createElement("span");
      who.className = "speaker";
      const what = document.createElement("span");
      what.className = "text";
      li.append(who, what);
      els.transcript.append(li);
      segments.set(segmentId, li);
    }
    li.className = speaker === "agent" ? "agent" : "user";
    li.dataset.final = String(isFinal);
    li.querySelector(".speaker").textContent = speaker === "agent" ? "Assistent" : "Sie";
    li.querySelector(".text").textContent = text;
    li.scrollIntoView({ block: "nearest" });
  }

  async function loadTenants() {
    const response = await fetch("/api/voice/tenants");
    if (!response.ok) throw new Error("tenants " + response.status);
    for (const tenant of await response.json()) {
      const option = document.createElement("option");
      option.value = tenant.slug;
      option.textContent = tenant.display_name;
      els.tenant.append(option);
    }
    els.tenant.disabled = false;
    els.start.disabled = false;
    setStatus("Bereit. Wählen Sie ein Verkehrsunternehmen und starten Sie das Gespräch.");
  }

  async function requestSession(slug) {
    const response = await fetch("/api/voice/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant: slug }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const code = typeof body.detail === "string" ? body.detail : "";
      throw new Error(ERRORS[code] || "Sitzung konnte nicht erstellt werden (" + response.status + ").");
    }
    return body;
  }

  function agentPresent(r) {
    return Array.from(r.remoteParticipants.values()).some((p) => p.isAgent);
  }

  function wireRoom(r) {
    r.on(LK.RoomEvent.TrackSubscribed, (track) => {
      if (track.kind === LK.Track.Kind.Audio) {
        const element = track.attach();
        element.hidden = true;
        document.body.append(element);
      }
    });
    r.on(LK.RoomEvent.TrackUnsubscribed, (track) => {
      track.detach().forEach((element) => element.remove());
    });
    r.on(LK.RoomEvent.AudioPlaybackStatusChanged, () => {
      els.unmute.hidden = r.canPlaybackAudio;
    });
    r.on(LK.RoomEvent.ParticipantConnected, (participant) => {
      if (participant.isAgent) clearAgentTimer();
    });
    r.on(LK.RoomEvent.ParticipantDisconnected, (participant) => {
      if (participant.isAgent && room === r) endSession("agent_left");
    });
    r.on(LK.RoomEvent.ParticipantAttributesChanged, (_changed, participant) => {
      const state = participant.attributes && participant.attributes["lk.agent.state"];
      if (state && AGENT_STATES[state]) setStatus(AGENT_STATES[state]);
    });
    r.on(LK.RoomEvent.Disconnected, () => {
      if (room !== r) return; // ended by us; endSession already set the status
      clearAgentTimer();
      room = null;
      setRunning(false);
      setStatus("Verbindung getrennt.");
    });
    r.registerTextStreamHandler("lk.transcription", async (reader, participantInfo) => {
      let message;
      try {
        message = await reader.readAll();
      } catch (error) {
        console.warn("Transkript-Stream abgebrochen", error);
        return;
      }
      const attributes = reader.info.attributes || {};
      if (!attributes["lk.transcribed_track_id"]) return;
      const speaker = participantInfo.identity === r.localParticipant.identity ? "user" : "agent";
      const segmentId = attributes["lk.segment_id"] || reader.info.id;
      upsertLine(segmentId, speaker, message, attributes["lk.transcription_final"] === "true");
    });
  }

  function describeError(error) {
    if (error && ERRORS[error.name]) return ERRORS[error.name];
    if (error instanceof Error && error.message) return error.message;
    return "Verbindung fehlgeschlagen.";
  }

  async function start() {
    setRunning(true);
    endReason = null;
    segments.clear();
    els.transcript.replaceChildren();
    setStatus("Verbinde …");
    try {
      const session = await requestSession(els.tenant.value);
      const r = new LK.Room({ adaptiveStream: true, dynacast: true });
      room = r;
      wireRoom(r);
      await r.connect(session.server_url, session.participant_token);
      // Publishing the microphone is a LocalParticipant method, not a Room method.
      await r.localParticipant.setMicrophoneEnabled(true);
      els.unmute.hidden = r.canPlaybackAudio;
      setStatus("Verbunden mit " + session.tenant.display_name + ". " + AGENT_STATES.initializing);
      if (!agentPresent(r)) {
        agentTimer = setTimeout(() => {
          if (room === r && !agentPresent(r)) endSession("agent_timeout");
        }, AGENT_JOIN_TIMEOUT_MS);
      }
    } catch (error) {
      console.error(error);
      const message = describeError(error);
      try {
        await endSession(null);
      } finally {
        setStatus(message);
      }
    }
  }

  els.start.addEventListener("click", start);
  els.stop.addEventListener("click", () => endSession(null));
  els.unmute.addEventListener("click", async () => {
    if (room) await room.startAudio();
    els.unmute.hidden = true;
  });

  if (!LK) {
    setStatus("LiveKit-Client konnte nicht geladen werden.");
    return;
  }
  loadTenants().catch((error) => {
    console.error(error);
    setStatus("Konfiguration konnte nicht geladen werden.");
  });
})();
