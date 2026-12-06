"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { api, spokenText, type Page, type Voices } from "@/lib/api";
import { usePersistentState } from "@/lib/usePersistentState";

const SPEEDS = [0.75, 1, 1.25, 1.5, 2];

type Status = "idle" | "loading" | "error" | "blocked" | "done";

function formatTime(seconds: number) {
  if (!Number.isFinite(seconds)) return "0:00";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

// Reads the current page aloud. With Auto-read on, it keeps going page after
// page: while one page plays, the next page's audio is requested in the
// background, so the server has generated and cached it before we need it.
export default function AudioPlayer({
  bookId,
  pageNumber,
  lastPage,
  page,
  onNextPage,
}: {
  bookId: number;
  pageNumber: number;
  lastPage: number;
  page: Page | null; // null while the page text is loading
  onNextPage: () => void;
}) {
  // One <audio> element for the whole book (only its src changes). Browsers
  // allow a later play() without a click only on an element the user has
  // already started, so it must never be re-created.
  const audioRef = useRef<HTMLAudioElement>(null);
  const prefetched = useRef(new Set<string>()); // "voice|page" audio we already asked the server to prepare
  const autoReadRef = useRef(false); // same value as autoRead, readable inside effects and events
  // Set when the voice changes mid-page: where to continue, and whether to keep playing.
  const resumeRef = useRef<{ fraction: number; play: boolean } | null>(null);

  const [autoRead, setAutoRead] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [status, setStatus] = useState<Status>("idle");
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [voiceList, setVoiceList] = useState<Voices | null>(null);
  const [savedVoice, setSavedVoice] = usePersistentState("bookmind.voice", "");
  // The saved voice if the server still offers it, otherwise the server's default.
  // ("" until the list arrives: the URL then has no ?voice= and the server uses its default.)
  const voice = voiceList?.voices.some((v) => v.id === savedVoice) ? savedVoice : (voiceList?.default ?? "");

  // Only headers/footers/page numbers count as "nothing to read".
  const hasText = page === null || page.number !== pageNumber || spokenText(page).trim() !== "";

  function start() {
    const audio = audioRef.current;
    if (!audio) return;
    audio.defaultPlaybackRate = speed; // a new src resets the speed to the default
    audio.playbackRate = speed;
    audio.play().catch((e: Error) => {
      if (e.name === "NotAllowedError") setStatus("blocked"); // browser wants a click first
    });
  }

  // New page: reset the progress bar. In Auto-read mode, start reading it.
  // Only pageNumber is a dependency on purpose: turning Auto-read on or
  // changing speed must NOT restart the page from 0:00. That's why Auto-read
  // is read from a ref here instead of from state.
  useEffect(() => {
    setTime(0);
    setDuration(0);
    setStatus("idle");
    resumeRef.current = null; // a voice-change position belongs to the old page
    if (autoReadRef.current) start();
  }, [pageNumber]);

  // Which voices can the server read in?
  useEffect(() => {
    api.voices().then(setVoiceList).catch(() => setVoiceList(null)); // no menu: the default voice still works
  }, []);

  // New voice: the <audio> src changed, so the browser starts over at 0:00.
  // If the voice was changed while playing, continue at the same spot.
  useEffect(() => {
    setTime(0);
    setDuration(0);
    if (resumeRef.current?.play) start();
  }, [voice]);

  // Auto-read skips pages with no text (blank or image-only), instead of stopping there.
  useEffect(() => {
    if (!autoReadRef.current || !page || page.number !== pageNumber) return;
    if (!spokenText(page).trim() && pageNumber < lastPage) onNextPage();
  }, [page, pageNumber, lastPage, onNextPage]);

  function prefetchNext() {
    const next = pageNumber + 1;
    const key = `${voice}|${next}`; // each voice is generated (and cached) separately
    if (!autoReadRef.current || next > lastPage || prefetched.current.has(key)) return;
    prefetched.current.add(key);
    // The server generates and caches the audio before it responds, so we can
    // throw the response away without downloading it.
    fetch(api.audioUrl(bookId, next, voice), { credentials: "include" }) // send the cookie: the book belongs to this browser
      .then((res) => res.body?.cancel())
      .catch(() => prefetched.current.delete(key)); // let a later attempt retry
  }

  function togglePlay() {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) start();
    else audio.pause();
  }

  function toggleAutoRead() {
    const on = !autoRead;
    setAutoRead(on);
    autoReadRef.current = on;
    if (on && audioRef.current?.paused && hasText) start();
    if (!on) audioRef.current?.pause();
  }

  function changeSpeed(value: number) {
    setSpeed(value);
    const audio = audioRef.current;
    if (audio) {
      audio.defaultPlaybackRate = value;
      audio.playbackRate = value;
    }
  }

  function changeVoice(id: string) {
    const audio = audioRef.current;
    if (audio && duration) resumeRef.current = { fraction: audio.currentTime / duration, play: !audio.paused };
    setSavedVoice(id); // the new src loads on the next render; the voice effect resumes it
  }

  function seek(seconds: number) {
    if (audioRef.current) audioRef.current.currentTime = seconds;
    setTime(seconds);
  }

  function handleEnded() {
    setPlaying(false);
    if (!autoReadRef.current) return;
    if (pageNumber < lastPage) {
      onNextPage();
    } else {
      setStatus("done");
      setAutoRead(false);
      autoReadRef.current = false;
    }
  }

  const statusText = !hasText
    ? "No text on this page to read."
    : {
        idle: autoRead ? "Auto-read on: keeps reading into the next page." : `Page ${pageNumber}`,
        loading: "Generating audio… (first play of a page takes about 15 s)",
        error: "Couldn't load audio for this page.",
        blocked: "Your browser paused auto-play. Press play to continue.",
        done: "Finished the book.",
      }[status];

  const progress = duration ? (time / duration) * 100 : 0;

  return (
    <div className="card player">
      <audio
        ref={audioRef}
        preload="none"
        src={api.audioUrl(bookId, pageNumber, voice)}
        onPlay={() => {
          setPlaying(true);
          if (audioRef.current && audioRef.current.readyState < 3) setStatus("loading");
        }}
        onPlaying={() => {
          setStatus("idle");
          prefetchNext();
        }}
        onWaiting={() => setStatus("loading")}
        onPause={() => {
          setPlaying(false);
          setStatus((s) => (s === "loading" ? "idle" : s));
        }}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
        onDurationChange={(e) => setDuration(e.currentTarget.duration)}
        onLoadedMetadata={(e) => {
          // After a voice change: jump to the same point in the page (the same
          // % through it; the new voice may read faster or slower).
          const resume = resumeRef.current;
          resumeRef.current = null;
          if (resume && Number.isFinite(e.currentTarget.duration)) e.currentTarget.currentTime = resume.fraction * e.currentTarget.duration;
        }}
        onEnded={handleEnded}
        onError={() => {
          setPlaying(false);
          if (hasText) setStatus("error");
        }}
      />

      <button
        className={`play-button ${status === "loading" ? "is-loading" : ""}`}
        onClick={togglePlay}
        disabled={!hasText}
        aria-label={playing ? "Pause" : "Play"}
      >
        {playing ? (
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="6" y="5" width="4" height="14" rx="1" />
            <rect x="14" y="5" width="4" height="14" rx="1" />
          </svg>
        ) : (
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z" />
          </svg>
        )}
      </button>

      <div className="player-main">
        <p className={`player-status ${status === "error" ? "error" : ""}`}>{statusText}</p>
        <input
          type="range"
          className="player-seek"
          min={0}
          max={duration || 0}
          step={0.1}
          value={time}
          disabled={!duration}
          onChange={(e) => seek(Number(e.target.value))}
          aria-label="Position in this page's audio"
          style={{ "--progress": `${progress}%` } as CSSProperties}
        />
        <div className="player-times">
          <span>{formatTime(time)}</span>
          <span>{formatTime(duration)}</span>
        </div>
      </div>

      <div className="player-side">
        {voiceList && voiceList.voices.length > 1 && (
          <select
            className="player-speed player-voice"
            value={voice}
            onChange={(e) => changeVoice(e.target.value)}
            aria-label="Narrator voice"
            title="Narrator voice"
          >
            {voiceList.voices.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
        )}
        <select
          className="player-speed"
          value={speed}
          onChange={(e) => changeSpeed(Number(e.target.value))}
          aria-label="Playback speed"
        >
          {SPEEDS.map((s) => (
            <option key={s} value={s}>
              {s}×
            </option>
          ))}
        </select>
        <button
          role="switch"
          aria-checked={autoRead}
          className={`switch ${autoRead ? "on" : ""}`}
          onClick={toggleAutoRead}
        >
          <span className="switch-track">
            <span className="switch-knob" />
          </span>
          Auto-read
        </button>
      </div>
    </div>
  );
}
