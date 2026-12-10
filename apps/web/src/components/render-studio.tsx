"use client";

import { useCallback, useEffect, useState } from "react";
import type { ChangeEvent, ReactNode } from "react";
import { Button, buttonClasses } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/fields";
import { api, files } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatBytes, formatClock, formatDate, formatSeconds, humanize } from "@/lib/format";
import type { Project } from "@/types/project";
import type {
  CharacterMotion,
  Executor,
  GitHubCheck,
  GitHubSummary,
  MusicMode,
  QualityId,
  RenderJob,
  RenderOverview,
  RenderSettings,
  RenderSettingsPatch,
  SubtitleMode,
  Timeline,
} from "@/types/render";

const STAGE: Record<string, string> = {
  queued: "Waiting for its turn",
  check: "Checking the project",
  frames: "Drawing the frames",
  transitions: "Blending the transitions",
  audio: "Making the sound",
  encode: "Encoding the video",
  finish: "Finishing",
  package: "Building the package",
  upload: "Sending the package to GitHub",
  "github-queued": "Waiting for GitHub to start",
  "github-setup": "GitHub is getting ready",
  "github-fetch": "GitHub is opening the package",
  "github-render": "GitHub is rendering",
  "github-upload": "GitHub is saving the result",
  collect: "Bringing the video back",
};

const STATUS: Record<string, string> = {
  queued: "Waiting",
  running: "Running",
  succeeded: "Finished",
  failed: "Failed",
  cancelled: "Stopped",
};

const FILE_LABEL: Record<string, string> = {
  video: "Video, MP4",
  narration: "Voice-over, WAV",
  captions: "Subtitles, SRT",
  storyboard: "Storyboard, JPEG",
  project: "Project data, JSON",
  log: "Render log",
};

const POLL_MS = 1500;

function TrackRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[5.5rem_1fr] items-center gap-3">
      <span className="truncate text-sm text-neutral-600">{label}</span>
      <div className="relative h-7 overflow-hidden border border-neutral-300 bg-white">{children}</div>
    </div>
  );
}

/** Every scene, the voice, the subtitles and the sound on one time axis. Pure CSS, positions in percent. */
function TimelineView({ timeline, labels }: { timeline: Timeline; labels: Record<string, string> }) {
  const total = timeline.duration_seconds;
  const left = (t: number) => `${(t / total) * 100}%`;
  const span = (a: number, b: number) => `${((b - a) / total) * 100}%`;
  const sounds = Array.from(new Set(timeline.tracks.sfx.map((clip) => clip.sound)));

  return (
    <div className="space-y-2">
      <TrackRow label="Scenes">
        {timeline.scenes.map((scene) => (
          <div
            key={scene.id}
            title={`${scene.index + 1}. ${scene.title}, ${formatSeconds(scene.duration)}`}
            className={cn(
              "absolute inset-y-0 truncate px-2 text-xs leading-7 text-white",
              scene.index % 2 === 0 ? "bg-black" : "bg-neutral-700",
            )}
            style={{ left: left(scene.start), width: span(scene.start, scene.end) }}
          >
            {scene.index + 1}
          </div>
        ))}
        {timeline.scenes
          .filter((scene) => scene.transition_out.type !== "cut")
          .map((scene) => (
            <div
              key={`${scene.id}-transition`}
              title={`${humanize(scene.transition_out.type)}, ${scene.transition_out.seconds} s`}
              className="absolute inset-y-0 bg-white/60"
              style={{
                left: left(scene.narration_end - scene.transition_out.seconds / 2),
                width: span(0, scene.transition_out.seconds),
              }}
            />
          ))}
      </TrackRow>
      <TrackRow label="Voice">
        {timeline.tracks.voice.map((item) => (
          <div
            key={item.id}
            title={item.text}
            className={cn("absolute inset-y-1", item.kind === "dialogue" ? "bg-neutral-500" : "bg-black")}
            style={{ left: left(item.start), width: span(item.start, item.end) }}
          />
        ))}
      </TrackRow>
      <TrackRow label="Subtitles">
        {timeline.tracks.subtitles.map((cue) => (
          <div
            key={cue.index}
            title={cue.text}
            className="absolute inset-y-2 bg-neutral-800"
            style={{ left: left(cue.start), width: span(cue.start, cue.end) }}
          />
        ))}
      </TrackRow>
      {timeline.tracks.music.length > 0 ? (
        <TrackRow label="Music">
          {timeline.tracks.music.map((clip) => (
            <div
              key={`${clip.start}-${clip.mood ?? clip.file}`}
              className="absolute inset-y-0 truncate border-r border-white bg-neutral-300 px-2 text-xs leading-7"
              style={{ left: left(clip.start), width: span(clip.start, clip.end) }}
            >
              {clip.source === "file" ? (clip.file ?? "File") : humanize(clip.mood ?? "neutral")}
            </div>
          ))}
        </TrackRow>
      ) : null}
      {sounds.map((sound) => (
        <TrackRow key={sound} label={labels[sound] ?? humanize(sound)}>
          {timeline.tracks.sfx
            .filter((clip) => clip.sound === sound)
            .map((clip) => (
              <div
                key={`${sound}-${clip.start}`}
                className="absolute inset-y-2 bg-neutral-400"
                style={{ left: left(clip.start), width: span(clip.start, clip.end) }}
              />
            ))}
        </TrackRow>
      ))}
      <div className="grid grid-cols-[5.5rem_1fr] gap-3 text-xs text-neutral-500">
        <span />
        <div className="flex justify-between">
          <span>0:00</span>
          <span>{formatClock(total)}</span>
        </div>
      </div>
    </div>
  );
}

function JobProgress({ job, stopping, onStop }: { job: RenderJob; stopping: boolean; onStop: () => void }) {
  const percent = Math.round(job.progress * 100);
  return (
    <div className="space-y-3" role="status" aria-live="polite">
      <div className="flex items-baseline justify-between gap-6 text-sm">
        <span>{job.cancel_requested ? "Stopping" : (STAGE[job.status === "queued" ? "queued" : job.stage] ?? humanize(job.stage))}</span>
        <span className="tabular-nums text-neutral-600">{percent}%</span>
      </div>
      <div
        role="progressbar"
        aria-label="Render progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="h-0.5 w-full bg-neutral-200"
      >
        <div className="h-0.5 bg-black transition-all duration-500" style={{ width: `${percent}%` }} />
      </div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <Button variant="secondary" size="sm" onClick={onStop} disabled={stopping || job.cancel_requested}>
          Stop
        </Button>
        <RunLink job={job} />
      </div>
    </div>
  );
}

function RunLink({ job }: { job: RenderJob }) {
  if (!job.github_run_url) return null;
  return (
    <a
      href={job.github_run_url}
      target="_blank"
      rel="noreferrer"
      className="text-sm underline underline-offset-4 transition-colors duration-200 hover:text-neutral-600"
    >
      View the run on GitHub
    </a>
  );
}

const WHERE: { id: Executor; label: string }[] = [
  { id: "local", label: "This computer" },
  { id: "github", label: "GitHub" },
];

/** Choose where the video is made, and for GitHub show whether it is set up. */
function WherePicker({
  value,
  onChange,
  github,
}: {
  value: Executor;
  onChange: (value: Executor) => void;
  github: GitHubSummary;
}) {
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<GitHubCheck | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function check() {
    setChecking(true);
    setProblem(null);
    try {
      setResult(await api.checkGitHub());
    } catch (err) {
      setResult(null);
      setProblem(err instanceof Error ? err.message : "The connection could not be checked.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <p className="text-sm font-medium">Where to make the video</p>
        <div role="group" aria-label="Where to make the video" className="inline-flex overflow-hidden rounded-full border border-black">
          {WHERE.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              aria-pressed={value === id}
              onClick={() => onChange(id)}
              className={cn(
                "px-4 py-1.5 text-sm transition-colors duration-200",
                value === id ? "bg-black text-white" : "bg-white text-black hover:bg-neutral-100",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {value === "github" ? (
        <div className="max-w-xl space-y-3 border border-neutral-300 px-4 py-4 text-sm">
          {github.configured ? (
            <>
              <p>
                Rendered by the workflow <span className="font-medium">{github.workflow}</span> in{" "}
                <span className="font-medium">{github.repo}</span>, on the branch <span className="font-medium">{github.ref}</span>.{" "}
                {github.callbacks
                  ? "Live progress is on."
                  : "Progress is read from GitHub every few seconds, so the bar moves in larger steps."}
              </p>
              <Button variant="secondary" size="sm" onClick={() => void check()} disabled={checking}>
                {checking ? "Checking" : "Check the connection"}
              </Button>
              {problem ? (
                <p role="alert" className="text-neutral-700">
                  {problem}
                </p>
              ) : null}
              {result ? (
                <ul className="space-y-1 text-neutral-700" aria-live="polite">
                  {result.checks.map((item) => (
                    <li key={item.key} className="flex gap-3">
                      <span
                        aria-hidden="true"
                        className={cn("mt-2 h-1.5 w-1.5 shrink-0 border border-black", item.ok ? "bg-black" : "bg-white")}
                      />
                      <span>
                        <span className="sr-only">{item.ok ? "Passed: " : "Problem: "}</span>
                        {item.message}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </>
          ) : (
            <>
              <p className="font-medium">Rendering on GitHub is not set up yet</p>
              <p className="text-neutral-700">
                Set {github.missing.join(" and ")} in the API&apos;s environment, then restart the API. The steps are in
                docs/github-actions.md.
              </p>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}

function LogView({ jobId, refreshKey }: { jobId: string; refreshKey: string }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let active = true;
    fetch(files.renderLog(jobId), { cache: "no-store" })
      .then((response) => response.text())
      .then((body) => active && setText(body))
      .catch(() => active && setText("The log could not be loaded."));
    return () => {
      active = false;
    };
  }, [open, jobId, refreshKey]);

  return (
    <div className="space-y-2">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="text-sm text-neutral-600 underline underline-offset-4 transition-colors hover:text-black"
      >
        {open ? "Hide log" : "Show log"}
      </button>
      {open ? (
        <pre className="max-h-64 overflow-auto border border-neutral-300 p-3 text-xs leading-relaxed whitespace-pre-wrap">
          {text ?? "Loading"}
        </pre>
      ) : null}
    </div>
  );
}

const QA_LABEL: Record<string, string> = {
  format: "Format",
  duration: "Length",
  loudness: "Loudness",
  motion: "Motion",
  frames: "Picture",
  captions: "Captions",
};
const QA_STATUS: Record<string, string> = { pass: "passed", fail: "failed", skipped: "not checked" };

function LatestRender({ job, current }: { job: RenderJob; current: boolean }) {
  const video = job.video;
  const hasVideo = job.files.some((file) => file.name === "video.mp4");
  const hasSheet = job.files.some((file) => file.name === "storyboard.jpg");
  return (
    <div className="space-y-6">
      {!current ? (
        <p role="status" className="border border-neutral-300 px-4 py-3 text-sm">
          The project has changed since this video was made. Render again to include the changes.
        </p>
      ) : null}
      {hasVideo ? (
        <div className="space-y-3">
          <video
            controls
            preload="metadata"
            src={files.renderFile(job.id, "video.mp4")}
            className="max-h-[70vh] w-full max-w-3xl bg-black"
            style={video ? { aspectRatio: `${video.width} / ${video.height}` } : undefined}
          />
          {video ? (
            <p className="text-sm text-neutral-500">
              {video.width} by {video.height}, {video.fps} frames per second, {formatSeconds(video.duration_seconds)},{" "}
              {formatBytes(video.bytes)}
            </p>
          ) : null}
          {job.loudness && job.loudness.lufs !== null && job.loudness.true_peak_dbtp !== null ? (
            <p className="text-sm text-neutral-500">
              Loudness {job.loudness.lufs.toFixed(1)} LUFS, true peak {job.loudness.true_peak_dbtp.toFixed(1)} dBTP.{" "}
              {job.loudness.within_target
                ? `Inside the target of ${job.loudness.target_lufs} LUFS and at most ${job.loudness.true_peak_limit_dbtp} dBTP.`
                : `Outside the target of ${job.loudness.target_lufs} LUFS and at most ${job.loudness.true_peak_limit_dbtp} dBTP.`}
            </p>
          ) : null}
        </div>
      ) : null}
      {job.qa ? (
        <div className="space-y-2">
          <h4 className="text-sm font-medium">
            Automatic checks: {job.qa.passed ? "none failed" : `${job.qa.checks.filter((c) => c.status === "fail").length} failed`}
          </h4>
          <ul className="space-y-1 text-sm">
            {job.qa.checks.map((check) => (
              <li key={check.key}>
                <span className="font-medium">
                  {QA_LABEL[check.key] ?? check.key}, {QA_STATUS[check.status]}.
                </span>{" "}
                <span className="text-neutral-500">{check.message}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <ul className="flex flex-wrap gap-3">
        {job.files.map((file) => (
          <li key={file.name}>
            <a
              href={files.renderFile(job.id, file.name, true)}
              download={file.name}
              className={buttonClasses("secondary", "sm")}
            >
              {FILE_LABEL[file.kind] ?? file.name}, {formatBytes(file.bytes)}
            </a>
          </li>
        ))}
      </ul>
      {hasSheet ? (
        <div className="space-y-2">
          <h4 className="text-sm font-medium">Storyboard</h4>
          {/* The sheet is a JPEG written by the API, so next/image has nothing to optimise. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={files.renderFile(job.id, "storyboard.jpg")}
            alt="One picture from each scene of the video"
            className="w-full max-w-3xl border border-neutral-300"
          />
        </div>
      ) : null}
    </div>
  );
}

/** The place chosen by the person, or else this computer, or GitHub when only GitHub can render now. */
function pickExecutor(where: Executor | null, overview: RenderOverview): Executor {
  if (where) return where;
  return overview.ready || !overview.github.ready ? "local" : "github";
}

export function RenderStudio({ project }: { project: Project }) {
  const [overview, setOverview] = useState<RenderOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quality, setQuality] = useState<QualityId | null>(null);
  const [where, setWhere] = useState<Executor | null>(null);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [saving, setSaving] = useState(false);
  const [live, setLive] = useState<RenderJob | null>(null);
  const [musicVolume, setMusicVolume] = useState(0.5);
  const [ambienceVolume, setAmbienceVolume] = useState(0.5);
  const [effectsVolume, setEffectsVolume] = useState(0.5);
  const [endCard, setEndCard] = useState("");

  const refresh = useCallback(async () => {
    try {
      setOverview(await api.getRenderOverview(project.id));
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "The render state could not be loaded.");
    }
  }, [project.id]);

  const refreshKey = `${project.status}:${project.updated_at}`;
  useEffect(() => {
    void refresh();
  }, [refresh, refreshKey]);

  // Voice and visuals are changed in the sections above, so look again when the person returns to this tab.
  useEffect(() => {
    const onFocus = () => void refresh();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [refresh]);

  useEffect(() => {
    if (overview) {
      setMusicVolume(overview.settings.music_volume);
      setAmbienceVolume(overview.settings.ambience_volume);
      setEffectsVolume(overview.settings.effects_volume);
      setEndCard(overview.settings.end_card_text);
    }
  }, [overview]);

  const activeId = overview?.active_job?.id ?? null;
  useEffect(() => {
    if (!activeId) return;
    let stopped = false;
    const timer = window.setInterval(async () => {
      try {
        const job = await api.getRenderJob(activeId);
        if (stopped) return;
        setLive(job);
        if (job.status !== "queued" && job.status !== "running") {
          stopped = true;
          window.clearInterval(timer);
          await refresh();
        }
      } catch (err) {
        if (!stopped) setError(err instanceof Error ? err.message : "The render could not be checked.");
      }
    }, POLL_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [activeId, refresh]);

  async function saveSettings(patch: RenderSettingsPatch) {
    setError(null);
    setSaving(true);
    try {
      setOverview(await api.setRenderSettings(project.id, patch));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The settings could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  function commitVolume(key: "music_volume" | "ambience_volume" | "effects_volume", value: number) {
    if (overview && overview.settings[key] !== value) void saveSettings({ [key]: value });
  }

  async function start() {
    if (!overview) return;
    const executor = pickExecutor(where, overview);
    setError(null);
    setStarting(true);
    try {
      setLive(await api.startRender(project.id, quality ?? overview.default_quality, executor));
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The render could not be started.");
    } finally {
      setStarting(false);
    }
  }

  async function stop(job: RenderJob) {
    setStopping(true);
    try {
      setLive(await api.cancelRender(job.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The render could not be stopped.");
    } finally {
      setStopping(false);
    }
  }

  async function again(job: RenderJob) {
    setError(null);
    try {
      setLive(await api.retryRender(job.id));
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The render could not be started.");
    }
  }

  if (loadError) {
    return (
      <div role="alert" className="space-y-3 border border-black p-6">
        <p>{loadError}</p>
        <Button variant="secondary" size="sm" onClick={() => void refresh()}>
          Try again
        </Button>
      </div>
    );
  }
  if (!overview) {
    return (
      <p className="text-neutral-500" role="status">
        Loading
      </p>
    );
  }

  const settings: RenderSettings = overview.settings;
  const active = overview.active_job;
  const job = active ? (live && live.id === active.id ? live : active) : null;
  const executor = pickExecutor(where, overview);
  const readyHere = executor === "github" ? overview.github.ready : overview.ready;
  // Rendering on GitHub does not need FFmpeg on this computer, so that check is left out of the list.
  const unmet = overview.checks.filter((check) => !check.ok && !(executor === "github" && check.key === "ffmpeg"));
  const chosen = overview.qualities.find((q) => q.id === (quality ?? overview.default_quality));
  const locked = Boolean(active) || saving;
  const finished = overview.jobs.filter((entry) => entry.status !== "queued" && entry.status !== "running");

  return (
    <div className="space-y-12">
      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}

      {unmet.length > 0 ? (
        <div className="space-y-3 border border-neutral-300 px-4 py-4">
          <p className="text-sm font-medium">Before the video can be made</p>
          <ul className="space-y-1 text-sm text-neutral-700">
            {unmet.map((check) => (
              <li key={check.key} className="flex gap-3">
                <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 border border-black" />
                <span>{check.message}</span>
              </li>
            ))}
          </ul>
          <Button variant="secondary" size="sm" onClick={() => void refresh()}>
            Check again
          </Button>
        </div>
      ) : null}

      {overview.warnings.length > 0 ? (
        <ul role="status" className="list-disc space-y-1 border border-neutral-300 px-4 py-3 pl-8 text-sm text-neutral-700">
          {overview.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}

      {overview.timeline ? (
        <section className="space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
            <h3 className="text-lg font-semibold">Timeline</h3>
            <p className="text-sm text-neutral-500">
              {overview.timeline.scenes.length} scenes, {formatSeconds(overview.timeline.duration_seconds)}, set by the
              voice-over
            </p>
          </div>
          <TimelineView timeline={overview.timeline} labels={overview.ambience_labels} />
          <p className="max-w-prose text-sm text-neutral-500">
            The narration sets the pace. A transition is centred on the cut, so each scene stays on screen a moment
            longer than its speech and nothing that is said is lost.
          </p>
        </section>
      ) : null}

      <section className="space-y-6">
        <h3 className="text-lg font-semibold">Sound and subtitles</h3>
        <div className="grid gap-6 sm:grid-cols-2">
          <Field
            label="Subtitles"
            htmlFor="render-subtitles"
            hint="Off unless you turn them on. The .srt file is always saved with the video, whatever you choose."
          >
            <Select
              id="render-subtitles"
              value={settings.subtitles}
              disabled={locked}
              onChange={(event: ChangeEvent<HTMLSelectElement>) =>
                void saveSettings({ subtitles: event.target.value as SubtitleMode })
              }
            >
              <option value="off">None</option>
              <option value="burned">Drawn into the picture</option>
              <option value="soft">Separate track</option>
              <option value="both">Both</option>
            </Select>
          </Field>

          {settings.subtitles === "burned" || settings.subtitles === "both" ? (
            <Field
              label="Light up each word"
              htmlFor="render-subtitle-highlight"
              hint="Each word turns gold as it is spoken. The word times are estimated from letter counts, so they can be a little off."
            >
              <Select
                id="render-subtitle-highlight"
                value={settings.subtitle_highlight ? "on" : "off"}
                disabled={locked}
                onChange={(event: ChangeEvent<HTMLSelectElement>) =>
                  void saveSettings({ subtitle_highlight: event.target.value === "on" })
                }
              >
                <option value="off">No</option>
                <option value="on">Yes</option>
              </Select>
            </Field>
          ) : null}

          <Field
            label="Character movement"
            htmlFor="render-motion"
            hint="Moving arms and legs, blinking, and a mouth that follows the voice. It follows the loudness of the voice, not the words."
          >
            <Select
              id="render-motion"
              value={settings.character_motion}
              disabled={locked}
              onChange={(event: ChangeEvent<HTMLSelectElement>) =>
                void saveSettings({ character_motion: event.target.value as CharacterMotion })
              }
            >
              <option value="full">Full: movement and speaking</option>
              <option value="basic">Basic: breathing only</option>
            </Select>
          </Field>

          <Field label="Music" htmlFor="render-music" hint="Quiet, and lowered while someone speaks.">
            <Select
              id="render-music"
              value={settings.music}
              disabled={locked}
              onChange={(event: ChangeEvent<HTMLSelectElement>) => {
                const music = event.target.value as MusicMode;
                void saveSettings(
                  music === "file" ? { music, music_file: settings.music_file ?? overview.music_files[0] ?? null } : { music },
                );
              }}
            >
              <option value="generated">Made for each scene mood</option>
              <option value="file" disabled={overview.music_files.length === 0}>
                A CC0 file from assets/music
              </option>
              <option value="off">None</option>
            </Select>
          </Field>

          {settings.music === "file" ? (
            <Field label="Music file" htmlFor="render-music-file">
              <Select
                id="render-music-file"
                value={settings.music_file ?? ""}
                disabled={locked}
                onChange={(event: ChangeEvent<HTMLSelectElement>) => void saveSettings({ music_file: event.target.value })}
              >
                {overview.music_files.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}

          {Object.keys(overview.music_blocked).length > 0 ? (
            <details className="rounded-lg border border-neutral-200 px-4 py-3 sm:col-span-2">
              <summary className="cursor-pointer text-sm font-medium">
                {Object.keys(overview.music_blocked).length} audio file(s) in assets/music cannot be used
              </summary>
              <ul className="space-y-2 pt-3 text-sm text-neutral-700">
                {Object.entries(overview.music_blocked).map(([name, why]) => (
                  <li key={name}>
                    <span className="font-medium">{name}</span>: {why}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}

          {settings.music !== "off" ? (
            <Field label={`Music volume, ${Math.round(musicVolume * 100)}%`} htmlFor="render-music-volume">
              <input
                id="render-music-volume"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={musicVolume}
                disabled={locked}
                onChange={(event) => setMusicVolume(Number(event.target.value))}
                onPointerUp={() => commitVolume("music_volume", musicVolume)}
                onKeyUp={() => commitVolume("music_volume", musicVolume)}
                onBlur={() => commitVolume("music_volume", musicVolume)}
                className="w-full accent-black disabled:opacity-40"
              />
            </Field>
          ) : null}

          <div className="space-y-2">
            <label htmlFor="render-ambience" className="flex items-center gap-3 text-sm font-medium">
              <input
                id="render-ambience"
                type="checkbox"
                checked={settings.ambience}
                disabled={locked}
                onChange={(event: ChangeEvent<HTMLInputElement>) => void saveSettings({ ambience: event.target.checked })}
                className="h-4 w-4 accent-black"
              />
              Ambient sound
            </label>
            <p className="text-sm text-neutral-500">Rain, water, wind and similar, chosen from each scene.</p>
          </div>

          {settings.ambience ? (
            <Field label={`Ambient volume, ${Math.round(ambienceVolume * 100)}%`} htmlFor="render-ambience-volume">
              <input
                id="render-ambience-volume"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={ambienceVolume}
                disabled={locked}
                onChange={(event) => setAmbienceVolume(Number(event.target.value))}
                onPointerUp={() => commitVolume("ambience_volume", ambienceVolume)}
                onKeyUp={() => commitVolume("ambience_volume", ambienceVolume)}
                onBlur={() => commitVolume("ambience_volume", ambienceVolume)}
                className="w-full accent-black disabled:opacity-40"
              />
            </Field>
          ) : null}

          <div className="space-y-2">
            <label htmlFor="render-effects" className="flex items-center gap-3 text-sm font-medium">
              <input
                id="render-effects"
                type="checkbox"
                checked={settings.sound_effects}
                disabled={locked}
                onChange={(event: ChangeEvent<HTMLInputElement>) => void saveSettings({ sound_effects: event.target.checked })}
                className="h-4 w-4 accent-black"
              />
              Sound effects
            </label>
            <p className="text-sm text-neutral-500">
              A door, a phone buzz, a crowd: the sounds named in each scene. Only approved CC0 files in assets/sfx are
              used.
            </p>
            {settings.sound_effects ? (
              <p className="text-sm text-neutral-500">
                {overview.sfx_available.length > 0
                  ? `Files found for: ${overview.sfx_available.join(", ")}.`
                  : "No approved sound-effect file was found, so no effect will be added."}{" "}
                A sound without a file is listed under the warnings above, not skipped quietly.
              </p>
            ) : null}
            {Object.keys(overview.sfx_blocked).length > 0 ? (
              <ul className="space-y-1 text-sm text-neutral-500">
                {Object.entries(overview.sfx_blocked).map(([file, why]) => (
                  <li key={file}>
                    {file} cannot be used: {why}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="space-y-2">
            <label htmlFor="render-polish" className="flex items-center gap-3 text-sm font-medium">
              <input
                id="render-polish"
                type="checkbox"
                checked={settings.polish}
                disabled={locked}
                onChange={(event: ChangeEvent<HTMLInputElement>) => void saveSettings({ polish: event.target.checked })}
                className="h-4 w-4 accent-black"
              />
              Polish
            </label>
            <p className="text-sm text-neutral-500">
              Characters who arrive or leave walk in and out, a sad scene slowly loses its colour and a hopeful one
              brightens, a question or exclamation gets a small bubble, the video opens with a quick push-in and ends on
              a slower fade. Quick transitions (whip, zoom) get a whoosh when sound effects are on and a file exists.
            </p>
          </div>

          {settings.polish ? (
            <div className="space-y-4">
              <label htmlFor="render-title-card" className="flex items-center gap-3 text-sm font-medium">
                <input
                  id="render-title-card"
                  type="checkbox"
                  checked={settings.title_card}
                  disabled={locked}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => void saveSettings({ title_card: event.target.checked })}
                  className="h-4 w-4 accent-black"
                />
                Show the title at the start
              </label>
              <Field
                label="Closing message"
                htmlFor="render-end-card"
                hint="Your own words, shown after the last line. Leave empty for none. Up to 160 characters."
              >
                <Input
                  id="render-end-card"
                  type="text"
                  maxLength={160}
                  value={endCard}
                  disabled={locked}
                  onChange={(event) => setEndCard(event.target.value)}
                  onBlur={() => {
                    if (endCard !== settings.end_card_text) void saveSettings({ end_card_text: endCard });
                  }}
                />
              </Field>
            </div>
          ) : null}

          {settings.sound_effects ? (
            <Field label={`Effects volume, ${Math.round(effectsVolume * 100)}%`} htmlFor="render-effects-volume">
              <input
                id="render-effects-volume"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={effectsVolume}
                disabled={locked}
                onChange={(event) => setEffectsVolume(Number(event.target.value))}
                onPointerUp={() => commitVolume("effects_volume", effectsVolume)}
                onKeyUp={() => commitVolume("effects_volume", effectsVolume)}
                onBlur={() => commitVolume("effects_volume", effectsVolume)}
                className="w-full accent-black disabled:opacity-40"
              />
            </Field>
          ) : null}
        </div>
      </section>

      <section className="space-y-6">
        <h3 className="text-lg font-semibold">Make the video</h3>
        {job ? (
          <div className="space-y-4">
            <JobProgress job={job} stopping={stopping} onStop={() => void stop(job)} />
            <LogView jobId={job.id} refreshKey={`${job.stage}`} />
          </div>
        ) : (
          <div className="space-y-6">
            <WherePicker value={executor} onChange={setWhere} github={overview.github} />
            <div className="flex flex-wrap items-end gap-4">
              <div className="w-full max-w-sm">
                <Field
                  label="Quality"
                  htmlFor="render-quality"
                  hint={chosen ? `${chosen.width} by ${chosen.height}, ${chosen.fps} frames per second. Use Preview to check the timing quickly.` : undefined}
                >
                  <Select
                    id="render-quality"
                    value={quality ?? overview.default_quality}
                    onChange={(event: ChangeEvent<HTMLSelectElement>) => setQuality(event.target.value as QualityId)}
                  >
                    {overview.qualities.map((q) => (
                      <option key={q.id} value={q.id}>
                        {q.label}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              <Button onClick={() => void start()} disabled={!readyHere || starting}>
                {starting ? "Starting" : executor === "github" ? "Render on GitHub" : "Render video"}
              </Button>
            </div>
          </div>
        )}
      </section>

      {overview.latest_render ? (
        <section className="space-y-6">
          <h3 className="text-lg font-semibold">Latest video</h3>
          <LatestRender job={overview.latest_render} current={overview.latest_is_current} />
        </section>
      ) : null}

      {finished.length > 0 ? (
        <section className="space-y-3">
          <h3 className="text-lg font-semibold">Renders</h3>
          <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
            {finished.map((entry) => (
              <li key={entry.id} className="space-y-2 py-4 text-sm">
                <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
                  <p>
                    <span className="font-medium">{STATUS[entry.status] ?? entry.status}</span>
                    <span className="text-neutral-500">
                      , {humanize(entry.quality)}
                      {entry.executor === "github" ? ", on GitHub" : ""}, {formatDate(entry.created_at)}
                    </span>
                  </p>
                  <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                    <RunLink job={entry} />
                    {!active && entry.status !== "succeeded" ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => void again(entry)}
                        disabled={!(entry.executor === "github" ? overview.github.ready : overview.ready)}
                      >
                        Render again
                      </Button>
                    ) : null}
                  </div>
                </div>
                {entry.error ? <p className="text-neutral-700">{entry.error}</p> : null}
                <LogView jobId={entry.id} refreshKey={entry.status} />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
