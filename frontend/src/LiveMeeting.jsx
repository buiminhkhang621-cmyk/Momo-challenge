import React, { useEffect, useRef, useState } from "react";
import { endpoints } from "./api.js";
import "./live-meeting.css";

// Restart MediaRecorder for each clip. A timeslice from one long WebM recording
// is not guaranteed to be decodable as an independent audio file.
const CLIP_MS = 15000;
const MAX_CHUNKS = 40; // at most 10 minutes for this demo build
const FORMATS = [
  ["audio/webm;codecs=opus", "webm"],
  ["audio/webm", "webm"],
  ["audio/mp4", "mp4"],
  ["audio/ogg;codecs=opus", "ogg"],
];

function supportedFormat() {
  if (typeof MediaRecorder === "undefined") return null;
  const match = FORMATS.find(([mime]) => MediaRecorder.isTypeSupported(mime));
  return match ? { mime: match[0], extension: match[1] } : null;
}

function asTranscript(clips) {
  return clips
    .slice()
    .sort((a, b) => a.index - b.index)
    .map((clip) => clip.text || "")
    .filter(Boolean)
    .join("\n")
    .trim();
}

export default function LiveMeeting({ onComplete, onActiveChange, disabled = false }) {
  const [phase, setPhase] = useState("idle");
  const [clips, setClips] = useState([]);
  const [error, setError] = useState("");
  const [seconds, setSeconds] = useState(0);
  const recorderRef = useRef(null);
  const streamRef = useRef(null);
  const timerRef = useRef(null);
  const tickerRef = useRef(null);
  const queueRef = useRef(Promise.resolve());
  const clipsRef = useRef([]);
  const indexRef = useRef(0);
  const sessionRef = useRef("");
  const stoppingRef = useRef(false);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
      stoppingRef.current = true;
      clearTimeout(timerRef.current);
      clearInterval(tickerRef.current);
      try {
        if (recorderRef.current?.state === "recording") recorderRef.current.stop();
      } catch { /* safe teardown */ }
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  function renderClips() {
    if (aliveRef.current) setClips(clipsRef.current.map((clip) => ({
      index: clip.index,
      status: clip.status,
      text: clip.text,
      error: clip.error,
    })));
  }

  function releaseMicrophone() {
    clearTimeout(timerRef.current);
    clearInterval(tickerRef.current);
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    recorderRef.current = null;
  }

  async function transcribe(clip) {
    clip.status = "transcribing";
    clip.error = null;
    renderClips();
    try {
      const data = new FormData();
      data.append("session_id", sessionRef.current);
      data.append("chunk_index", String(clip.index));
      data.append("file", clip.blob, `chunk-${clip.index}.${clip.extension}`);
      const result = await endpoints.liveTranscribe(data);
      if (result.chunk_index !== clip.index || result.session_id !== sessionRef.current) {
        throw new Error("Live ASR returned a mismatched clip index");
      }
      clip.text = result.transcript || "";
      clip.status = "done"; // silence can legitimately return empty text
      clip.blob = null; // release microphone data immediately after successful ASR
    } catch (exc) {
      clip.status = "failed";
      clip.error = exc.message || "ASR failed";
    }
    renderClips();
  }

  function enqueue(clip) {
    queueRef.current = queueRef.current.then(() => transcribe(clip));
    renderClips();
  }

  async function finalize() {
    releaseMicrophone();
    if (!aliveRef.current) return;
    setPhase("processing");
    await queueRef.current;
    if (!aliveRef.current) return;
    onActiveChange(false);
    if (clipsRef.current.some((clip) => clip.status === "failed")) {
      setPhase("retry");
      setError("Some clips could not be transcribed. Retry them before analyzing; no audio will be silently skipped.");
      return;
    }
    const fullTranscript = asTranscript(clipsRef.current);
    if (!fullTranscript) {
      setPhase("empty");
      setError("Whisper did not detect speech. Check microphone input and try again.");
      return;
    }
    setError("");
    setPhase("ready");
    // Reuse existing Analyze -> Incident Memory -> Readiness -> Approve flow.
    onComplete(fullTranscript);
  }

  function beginClip(format) {
    if (!aliveRef.current || stoppingRef.current) return;
    let recorder;
    try {
      recorder = new MediaRecorder(streamRef.current, {
        mimeType: format.mime,
        audioBitsPerSecond: 64000,
      });
    } catch (exc) {
      setError(`Cannot start this audio format: ${exc.message}`);
      stoppingRef.current = true;
      finalize();
      return;
    }
    recorderRef.current = recorder;
    const parts = [];
    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size) parts.push(event.data);
    };
    recorder.onerror = () => {
      stoppingRef.current = true;
      setError("Microphone recording failed. End the meeting and review captured clips.");
      if (recorder.state === "recording") recorder.stop();
    };
    recorder.onstop = () => {
      clearTimeout(timerRef.current);
      const blob = new Blob(parts, { type: recorder.mimeType || format.mime });
      if (blob.size) {
        const clip = {
          index: indexRef.current++,
          extension: format.extension,
          blob,
          text: "",
          error: null,
          status: "queued",
        };
        clipsRef.current.push(clip);
        enqueue(clip);
      }
      if (!aliveRef.current) return;
      if (indexRef.current >= MAX_CHUNKS) stoppingRef.current = true;
      if (stoppingRef.current) finalize();
      else beginClip(format);
    };
    try {
      recorder.start();
      timerRef.current = setTimeout(() => {
        if (recorder.state === "recording") recorder.stop();
      }, CLIP_MS);
    } catch (exc) {
      stoppingRef.current = true;
      setError(`Recording failed: ${exc.message}`);
      finalize();
    }
  }

  async function start() {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia || !window.isSecureContext) {
      setError("Microphone access requires HTTPS or localhost and browser permission.");
      return;
    }
    const format = supportedFormat();
    if (!format) {
      setError("This browser does not support WebM, MP4 or OGG audio recording. Try Chrome or Edge.");
      return;
    }
    setPhase("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
        video: false,
      });
      if (!aliveRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      streamRef.current = stream;
      stoppingRef.current = false;
      clipsRef.current = [];
      queueRef.current = Promise.resolve();
      indexRef.current = 0;
      sessionRef.current = crypto.randomUUID();
      setClips([]);
      setSeconds(0);
      onActiveChange(true);
      setPhase("recording");
      tickerRef.current = setInterval(() => setSeconds((seconds) => seconds + 1), 1000);
      stream.getAudioTracks().forEach((track) => {
        track.onended = () => {
          if (!stoppingRef.current) stop();
        };
      });
      beginClip(format);
    } catch (exc) {
      releaseMicrophone();
      onActiveChange(false);
      setPhase("idle");
      setError(exc.name === "NotAllowedError"
        ? "Microphone permission was denied. Allow access in browser settings."
        : `Could not open microphone: ${exc.message}`);
    }
  }

  function stop() {
    if (stoppingRef.current) return;
    stoppingRef.current = true;
    setPhase("ending");
    clearTimeout(timerRef.current);
    const recorder = recorderRef.current;
    if (recorder?.state === "recording") recorder.stop();
    else finalize();
  }

  async function retryFailed() {
    if (disabled) return;
    setError("");
    setPhase("processing");
    for (const clip of clipsRef.current.filter((clip) => clip.status === "failed")) {
      clip.status = "queued";
      enqueue(clip);
    }
    await queueRef.current;
    await finalize();
  }

  const transcript = asTranscript(clips);
  const failed = clips.filter((clip) => clip.status === "failed").length;
  const finished = clips.filter((clip) => clip.status === "done").length;
  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  const remainder = String(seconds % 60).padStart(2, "0");

  return <section className="live-meeting" aria-label="Live meeting capture">
    <div className="live-head">
      <div>
        <div className="eyebrow">LIVE / MICROPHONE</div>
        <h3>Meeting capture</h3>
      </div>
      <span className={`live-pill ${phase === "recording" ? "is-live" : ""}`}>
        {phase === "recording" ? "● Recording" : phase === "processing" ? "Transcribing" : "Ready"}
      </span>
    </div>
    <p className="helper">With participants' consent, capture short microphone clips and transcribe them with Whisper. AI proposes tasks after the meeting ends. No Case is saved until human approval.</p>
    <div className="live-controls">
      <strong className="live-time">{minutes}:{remainder}</strong>
      {phase === "recording" ? (
        <button className="btn primary" type="button" onClick={stop}>■ End meeting</button>
      ) : phase === "starting" || phase === "ending" || phase === "processing" ? (
        <button type="button" className="btn" disabled>Processing…</button>
      ) : phase === "retry" ? (
        <button type="button" className="btn primary" disabled={disabled} onClick={retryFailed}>Retry {failed} failed clip{failed === 1 ? "" : "s"}</button>
      ) : (
        <button type="button" className="btn primary" disabled={disabled} onClick={start}>● Start recording</button>
      )}
    </div>
    <p className="live-progress" role="status">{clips.length} clip{clips.length === 1 ? "" : "s"} captured · {finished} transcribed{failed ? ` · ${failed} failed` : ""}</p>
    {error && <p className="live-error" role="alert">{error}</p>}
    <div className="live-transcript">
      <div className="eyebrow">LIVE TRANSCRIPT / CHRONOLOGICAL</div>
      {clips.length === 0 && <p className="helper">Speech appears here after the first 15-second clip is processed.</p>}
      <ol aria-live="polite">
        {clips.map((clip) => (
          <li key={clip.index}>
            <span className="live-clip-index">#{String(clip.index + 1).padStart(2, "0")}</span>
            <span>{clip.status === "done" ? (clip.text || "[Silence]")
              : clip.status === "failed" ? `Transcription failed: ${clip.error}`
              : clip.status === "queued" ? "Queued for ASR…" : "Transcribing…"}</span>
          </li>
        ))}
      </ol>
    </div>
    {phase === "ready" && <p className="helper">Transcript sent for AI analysis. You can edit it in Meeting Intake before approval.</p>}
    {phase === "empty" && <p className="helper">Try again or paste a transcript in Meeting Intake.</p>}
    {transcript && <details className="live-raw"><summary>Copy current transcript</summary><textarea readOnly value={transcript} aria-label="Live transcript text" rows={5}/></details>}
  </section>;
}
