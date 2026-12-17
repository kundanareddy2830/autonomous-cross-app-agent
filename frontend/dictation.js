"use strict";

function dictationWav(samples) {
  const wav = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(wav);
  const put = (offset, value) => Array.from(value).forEach((character, index) => view.setUint8(offset + index, character.charCodeAt(0)));
  put(0, "RIFF");
  view.setUint32(4, wav.byteLength - 8, true);
  put(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  put(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let index = 0; index < samples.length; index++) view.setInt16(44 + index * 2, samples[index], true);
  return new Blob([wav], {type: "audio/wav"});
}

function openDictation() {
  const voice = state.caps.voice;
  if (!voice?.available) { notice("Configure the local Groq key to enable dictation."); return; }
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
    notice("Microphone recording is unavailable in this browser.");
    return;
  }
  const modal = el("dialog");
  const clock = node("p", "0:00", "dictation-clock");
  const waveform = node("span", "", "dictation-wave");
  waveform.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 5; i++) waveform.append(node("i"));
  waveform.hidden = true;
  const status = node("p", "Microphone access starts only after you choose Record.");
  status.setAttribute("role", "status");
  const meter = node("div", "", "dictation-meter");
  meter.append(waveform, clock);
  const samples = new Int16Array(16000 * Math.min(30, voice.max_seconds));
  let phase = "ready", stream, audio, capture, timer, started, used = 0;

  function stopCapture() {
    clearInterval(timer);
    stream?.getTracks().forEach((track) => track.stop());
    if (audio && audio.state !== "closed") audio.close().catch(() => {});
    waveform.hidden = true;
  }

  function dispose() {
    phase = "closed";
    stopCapture();
    samples.fill(0);
    document.removeEventListener("visibilitychange", hidden);
    window.removeEventListener("pagehide", dispose);
  }

  function hidden() { if (document.hidden && phase !== "closed") closeDialog(); }
  modal.addEventListener("close", dispose, {once: true});
  document.addEventListener("visibilitychange", hidden);
  window.addEventListener("pagehide", dispose, {once: true});

  const stop = button("Stop recording", () => finish(), "secondary");
  stop.hidden = true;
  const transmit = button("Send audio to Groq", () => {
    if (phase !== "review" || !used) return;
    const blob = dictationWav(samples.subarray(0, used));
    closeDialog();
    perform("Transcribing with Groq…", async () => {
      const result = await api("/api/voice", {
        audio: await fileBase64(blob), format: "audio/wav", authorize_audio: true, model: voice.model,
      });
      const composer = el("goal");
      const content = [composer.value, result.text].filter(Boolean).join("\n");
      if (content.length > composer.maxLength) {
        dialog("Transcript ready", node("p", result.text, "preserve"),
          button("Copy transcript", (event) => copyText(result.text, event.currentTarget)));
      } else {
        composer.value = content;
        composer.dispatchEvent(new Event("input", {bubbles: true}));
        composer.focus();
        toast("Transcript added for review");
      }
    });
  }, "primary");
  transmit.hidden = true;

  function finish() {
    if (phase !== "recording") return;
    phase = "review";
    stopCapture();
    stop.hidden = true;
    transmit.hidden = !used;
    status.textContent = used ? "Recording stopped. Sending shares this audio with Groq (" + voice.model +
      "). You can review the transcript before sending a message." : "No audio was captured. Close this panel to try again.";
  }

  const record = button("Record", async () => {
    if (phase !== "ready") return;
    phase = "requesting";
    record.disabled = true;
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1}});
      if (phase === "closed" || !modal.open || document.hidden) { stopCapture(); return; }
      audio = new AudioContext({sampleRate: 16000});
      await audio.audioWorklet.addModule("/recorder.js");
      if (phase === "closed") return;
      capture = new AudioWorkletNode(audio, "workspace-recorder");
      capture.port.onmessage = ({data}) => {
        if (phase !== "recording") return;
        const length = Math.min(data.length, samples.length - used);
        samples.set(data.subarray(0, length), used);
        used += length;
        if (used === samples.length) finish();
      };
      audio.createMediaStreamSource(stream).connect(capture);
      capture.connect(audio.destination);
      await audio.resume();
      if (phase === "closed") return;
      phase = "recording";
      record.hidden = true;
      stop.hidden = false;
      waveform.hidden = false;
      status.textContent = "Recording · up to " + voice.max_seconds + " seconds";
      started = performance.now();
      timer = setInterval(() => {
        const seconds = Math.min(voice.max_seconds, Math.floor((performance.now() - started) / 1000));
        clock.textContent = "0:" + String(seconds).padStart(2, "0");
        if (seconds >= voice.max_seconds) finish();
      }, 150);
    } catch {
      if (phase === "closed") return;
      stopCapture();
      phase = "ready";
      record.disabled = false;
      status.textContent = "Microphone access was denied or unavailable. Check this browser’s site permissions.";
    }
  }, "primary");
  dialog("Voice dictation", meter, status, node("div", "", "row"));
  el("dialog-body").lastElementChild.append(record, stop, transmit, button("Cancel recording", closeDialog));
}
