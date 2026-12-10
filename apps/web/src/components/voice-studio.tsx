"use client";

import { useCallback, useEffect, useState } from "react";
import { EmotionPanel } from "@/components/emotion-panel";
import { ProgressLine } from "@/components/progress-line";
import { SpeechPanel } from "@/components/speech-panel";
import { Button, buttonClasses } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/fields";
import { VoiceTestPanel } from "@/components/voice-test-panel";
import { api, files } from "@/lib/api";
import { cn } from "@/lib/cn";
import { humanize } from "@/lib/format";
import type { Project, ProjectInput } from "@/types/project";
import type {
  CastMember,
  CastSuggestion,
  EmotionModel,
  EnglishWords,
  QaStatus,
  SceneVoice,
  SceneVoiceStatus,
  SegmentOverrides,
  SegmentStatus,
  VoiceInfo,
  VoiceList,
  VoiceSegment,
  VoiceState,
} from "@/types/voice";

const SEGMENT_STATUS: Record<SegmentStatus, string> = {
  pending: "Not generated",
  ready: "Ready",
  stale: "Outdated",
  failed: "Failed",
};

const SCENE_STATUS: Record<SceneVoiceStatus, string> = {
  pending: "Not generated",
  partial: "Partly generated",
  stale: "Outdated",
  ready: "Ready",
  failed: "Failed",
};

const QA_LABEL: Record<QaStatus, string> = {
  ok: "Sounds fine",
  warn: "Check this line",
  fail: "Problem",
};

function QaNote({ segment }: { segment: VoiceSegment }) {
  const qa = segment.qa;
  if (segment.status !== "ready" || !qa || (qa.status === "ok" && qa.issues.length === 0)) return null;
  return (
    <div role={qa.status === "fail" ? "alert" : "status"} className="space-y-1 border border-neutral-300 px-4 py-3 text-sm">
      <p className="font-medium">
        {QA_LABEL[qa.status]}
        {qa.attempts && qa.attempts > 1 ? ", made twice" : ""}
      </p>
      <ul className="list-disc space-y-1 pl-5 text-neutral-700">
        {qa.issues.map((issue) => (
          <li key={issue.code}>{issue.message}</li>
        ))}
      </ul>
      {qa.basis === "default" ? (
        <p className="text-neutral-500">
          This voice's normal pace is only a guess so far, so pace problems are shown as warnings.
        </p>
      ) : null}
    </div>
  );
}

function seconds(value: number | null): string {
  return value === null ? "" : `${value.toFixed(1)} s`;
}

function sceneVersion(scene: SceneVoice): string {
  return [scene.duration_seconds, ...scene.segments.map((s) => s.audio_version)].join("-");
}

const GENDER_WORD = { male: "Male", female: "Female", unknown: "" } as const;
const AGE_WORD = { child: "child", teen: "teenager", adult: "adult", elder: "elder", unknown: "" } as const;

function describeMember(member: CastMember): string {
  const parts = [GENDER_WORD[member.gender], AGE_WORD[member.age_group]].filter(Boolean);
  return parts.length > 0 ? parts.join(", ") : "Gender and age not set";
}

function CastPanel({
  projectId,
  cast,
  voices,
  disabled,
  onChoose,
  onApply,
}: {
  projectId: string;
  cast: CastMember[];
  voices: VoiceInfo[];
  disabled: boolean;
  onChoose: (characterId: string, voiceId: string) => void;
  onApply: (assignments: Record<string, string>) => void;
}) {
  const [suggestions, setSuggestions] = useState<CastSuggestion[] | null>(null);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const speaking = cast.filter((member) => member.lines > 0);
  if (speaking.length === 0) return null;

  const byCharacter = new Map((suggestions ?? []).map((item) => [item.character_id, item]));
  const labelOf = (id: string) => voices.find((voice) => voice.id === id)?.label ?? id;
  const usable = speaking.flatMap((member) => {
    const item = byCharacter.get(member.character_id);
    return item?.voice_id && item.voice_id !== member.voice_id ? [[member.character_id, item.voice_id] as const] : [];
  });

  async function suggest() {
    setAsking(true);
    setAskError(null);
    try {
      setSuggestions(await api.getCastSuggestion(projectId));
    } catch (err) {
      setAskError(err instanceof Error ? err.message : "The voices could not be suggested.");
    } finally {
      setAsking(false);
    }
  }

  return (
    <section className="space-y-4" aria-labelledby="cast-heading">
      <div className="space-y-1">
        <h3 id="cast-heading" className="text-lg font-semibold">
          Character voices
        </h3>
        <p className="max-w-prose text-sm text-neutral-600">
          Give a character their own voice for their lines. Anyone left on the narrator&apos;s voice sounds like the
          narrator. Changing a voice marks only that character&apos;s lines as outdated.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" size="sm" disabled={disabled || asking} onClick={() => void suggest()}>
          {asking ? "Looking" : "Suggest voices"}
        </Button>
        {usable.length > 0 ? (
          <Button size="sm" disabled={disabled} onClick={() => onApply(Object.fromEntries(usable))}>
            Use all suggestions
          </Button>
        ) : null}
      </div>
      <p className="max-w-prose text-sm text-neutral-500">
        A suggestion uses only the gender and age set on each character and on each voice. Nothing is guessed, and
        nothing changes until you press Use.
      </p>
      {askError ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {askError}
        </p>
      ) : null}
      <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
        {speaking.map((member) => {
          const known = member.voice_id === null || voices.some((voice) => voice.id === member.voice_id);
          const item = byCharacter.get(member.character_id);
          return (
            <li key={member.character_id} className="grid gap-3 py-4 sm:grid-cols-[1fr_minmax(0,20rem)] sm:items-start">
              <div className="space-y-1">
                <p className="font-medium">{member.name}</p>
                <p className="text-sm text-neutral-500">
                  {member.lines} {member.lines === 1 ? "line" : "lines"}. {describeMember(member)}
                </p>
                {item ? (
                  <div className="space-y-2 text-sm">
                    {item.voice_id ? (
                      <>
                        <p>
                          Suggested: <span className="font-medium">{labelOf(item.voice_id)}</span>. {item.reason}
                          {item.shared_with.length > 0 ? ` Shared with ${item.shared_with.join(", ")}.` : ""}
                        </p>
                        {item.voice_id !== member.voice_id ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            disabled={disabled}
                            onClick={() => onChoose(member.character_id, item.voice_id as string)}
                          >
                            Use this voice
                          </Button>
                        ) : (
                          <p className="text-neutral-500">Already in use.</p>
                        )}
                      </>
                    ) : (
                      <p>No suggestion. {item.reason}</p>
                    )}
                  </div>
                ) : null}
              </div>
              <Select
                aria-label={`Voice for ${member.name}`}
                value={member.voice_id ?? ""}
                disabled={disabled}
                onChange={(event) => onChoose(member.character_id, event.target.value)}
              >
                <option value="">Same as narrator</option>
                {!known && member.voice_id ? <option value={member.voice_id}>{member.voice_id} (not available)</option> : null}
                {voices.map((voice) => (
                  <option key={voice.id} value={voice.id}>
                    {voice.label}
                    {voice.verified ? "" : " (not benchmarked)"}
                  </option>
                ))}
              </Select>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// The fields a user can change on one segment, with the limits the API enforces.
const OVERRIDE_FIELDS = [
  { key: "speed", label: "Speed", hint: "0.6 to 1.5", step: "0.05" },
  { key: "pitch", label: "Pitch", hint: "-4 to 4 semitones", step: "0.5" },
  { key: "intensity", label: "Intensity", hint: "0 to 2", step: "0.1" },
  { key: "pause_before", label: "Pause before", hint: "0 to 3 s", step: "0.05" },
  { key: "pause_after", label: "Pause after", hint: "0 to 3 s", step: "0.05" },
] as const;

type OverrideKey = (typeof OVERRIDE_FIELDS)[number]["key"];

function SegmentAdjust({
  segment,
  disabled,
  onSave,
  onClose,
}: {
  segment: VoiceSegment;
  disabled: boolean;
  onSave: (overrides: SegmentOverrides) => Promise<void>;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<OverrideKey, string>>(() => {
    const initial = {} as Record<OverrideKey, string>;
    for (const { key } of OVERRIDE_FIELDS) {
      const current = segment.overrides[key];
      initial[key] = current === undefined ? "" : String(current);
    }
    return initial;
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(overrides: SegmentOverrides) {
    setError(null);
    setSaving(true);
    try {
      await onSave(overrides);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The change could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  function save() {
    const overrides: SegmentOverrides = {};
    for (const { key } of OVERRIDE_FIELDS) {
      const text = values[key].trim();
      if (text === "") continue;
      const number = Number(text);
      if (!Number.isFinite(number)) {
        setError(`${key.replace("_", " ")} must be a number.`);
        return;
      }
      overrides[key] = number;
    }
    void submit(overrides);
  }

  return (
    <div className="space-y-4 border border-neutral-300 p-4">
      <p className="text-sm text-neutral-600">
        Leave a field empty to use the {humanize(segment.emotion).toLowerCase()} preset. Speed, pitch and intensity
        change the sound, so the segment must be generated again. Pauses apply at once.
      </p>
      <div className="grid gap-4 sm:grid-cols-3">
        {OVERRIDE_FIELDS.map(({ key, label, hint, step }) => (
          <Field key={key} label={label} htmlFor={`${segment.id}-${key}`} hint={hint}>
            <Input
              id={`${segment.id}-${key}`}
              type="number"
              inputMode="decimal"
              step={step}
              value={values[key]}
              placeholder={key === "intensity" ? "1" : String(segment.prosody[key])}
              onChange={(event) => setValues((current) => ({ ...current, [key]: event.target.value }))}
            />
          </Field>
        ))}
      </div>
      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-3">
        <Button size="sm" onClick={save} disabled={saving || disabled}>
          {saving ? "Saving" : "Save"}
        </Button>
        <Button size="sm" variant="secondary" onClick={() => void submit({})} disabled={saving || disabled}>
          Reset to preset
        </Button>
        <Button size="sm" variant="ghost" onClick={onClose} disabled={saving}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

function SegmentRow({
  projectId,
  segment,
  speaker,
  busy,
  canGenerate,
  onRegenerate,
  onSaveOverrides,
}: {
  projectId: string;
  segment: VoiceSegment;
  speaker: string;
  busy: boolean;
  canGenerate: boolean;
  onRegenerate: (segment: VoiceSegment) => void;
  onSaveOverrides: (segment: VoiceSegment, overrides: SegmentOverrides) => Promise<void>;
}) {
  const [adjusting, setAdjusting] = useState(false);
  const hasAudio = segment.status === "ready" || segment.status === "stale";
  const overridden = Object.keys(segment.overrides).length > 0;

  return (
    <li className="space-y-3 py-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <p className="text-sm">
          <span className="font-semibold">{speaker}</span>
          <span className="text-neutral-500">
            {" "}
            {humanize(segment.emotion)}
            {overridden ? ", adjusted" : ""}
          </span>
        </p>
        <p className={cn("text-sm", segment.status === "ready" ? "text-neutral-500" : "font-medium")}>
          {SEGMENT_STATUS[segment.status]}
          {hasAudio && segment.duration_seconds !== null ? `, ${seconds(segment.duration_seconds)}` : ""}
        </p>
      </div>
      <p className="font-serif leading-relaxed text-neutral-900">{segment.text}</p>
      {segment.spoken ? (
        <p className="text-sm text-neutral-600">
          <span className="font-medium">Said as:</span> <span lang="bn">{segment.spoken}</span>
        </p>
      ) : null}
      {segment.status === "failed" && segment.error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {segment.error}
        </p>
      ) : null}
      {hasAudio ? (
        <audio
          controls
          preload="none"
          className="h-10 w-full"
          src={files.segmentAudio(projectId, segment.id, segment.audio_version)}
        />
      ) : null}
      <QaNote segment={segment} />
      {adjusting ? (
        <SegmentAdjust
          segment={segment}
          disabled={busy}
          onSave={(overrides) => onSaveOverrides(segment, overrides)}
          onClose={() => setAdjusting(false)}
        />
      ) : (
        <div className="flex flex-wrap gap-3">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => onRegenerate(segment)}
            disabled={busy || !canGenerate}
          >
            {hasAudio ? "Regenerate" : "Generate"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAdjusting(true)} disabled={busy}>
            Adjust voice
          </Button>
        </div>
      )}
    </li>
  );
}

interface Props {
  project: Project;
  onProjectChange: (project: Project) => void;
}

export function VoiceStudio({ project, onProjectChange }: Props) {
  const [voices, setVoices] = useState<VoiceList | null>(null);
  const [state, setState] = useState<VoiceState | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [failures, setFailures] = useState<string[]>([]);
  const [savingVoice, setSavingVoice] = useState(false);
  const [segmentBusy, setSegmentBusy] = useState(false);
  const [castBusy, setCastBusy] = useState(false);
  const [emotionBusy, setEmotionBusy] = useState(false);
  const [speechBusy, setSpeechBusy] = useState(false);

  const busy = progress !== null || savingVoice || segmentBusy || castBusy || emotionBusy || speechBusy;
  const names = new Map(project.storyboard?.characters.map((c) => [c.id, c.name]) ?? []);

  useEffect(() => {
    let active = true;
    api
      .listVoices()
      .then((data) => active && setVoices(data))
      .catch((err: Error) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, []);

  // Reload whenever the project changes: an edit or a new voice can make segments outdated.
  const projectId = project.id;
  const version = `${project.updated_at}|${project.voice_id ?? ""}`;
  useEffect(() => {
    let active = true;
    api
      .getVoiceState(projectId)
      .then((data) => active && setState(data))
      .catch((err: Error) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, [projectId, version]);

  const languageVoices = (voices?.voices ?? []).filter((voice) => voice.language === project.language);
  const selected = languageVoices.find((voice) => voice.id === project.voice_id) ?? null;

  const blocker = (() => {
    if (!project.voice_id) return "Select a voice to generate narration.";
    if (voices && !selected) return "The selected voice is not available for this language. Choose another voice.";
    if (voices && !voices.ffmpeg_available) return "FFmpeg was not found on the server. Install it to generate audio.";
    if (selected && !selected.available) return `This voice cannot run: ${selected.detail}`;
    if (project.status !== "approved") return "Approve the storyboard to generate narration.";
    return null;
  })();
  const canGenerate = blocker === null;

  async function chooseVoice(voiceId: string) {
    setError(null);
    setSavingVoice(true);
    const input: ProjectInput = {
      title: project.title,
      story_text: project.story_text,
      language: project.language,
      aspect_ratio: project.aspect_ratio,
      target_duration_seconds: project.target_duration_seconds,
      voice_id: voiceId || null,
    };
    try {
      onProjectChange(await api.updateProject(project.id, input));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The voice could not be saved.");
    } finally {
      setSavingVoice(false);
    }
  }

  async function chooseCastVoice(characterId: string, voiceId: string) {
    if (!state) return;
    setError(null);
    setCastBusy(true);
    const chosen: Record<string, string | null> = {};
    for (const member of state.cast) if (member.voice_id) chosen[member.character_id] = member.voice_id;
    chosen[characterId] = voiceId || null;
    try {
      setState(await api.setVoiceCast(projectId, chosen));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The character voice could not be saved.");
    } finally {
      setCastBusy(false);
    }
  }

  /** Several characters at once, as the suggestion offers; everyone else keeps the voice they have. */
  async function applyCast(assignments: Record<string, string>) {
    if (!state) return;
    setError(null);
    setCastBusy(true);
    const chosen: Record<string, string | null> = {};
    for (const member of state.cast) if (member.voice_id) chosen[member.character_id] = member.voice_id;
    Object.assign(chosen, assignments);
    try {
      setState(await api.setVoiceCast(projectId, chosen));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The character voices could not be saved.");
    } finally {
      setCastBusy(false);
    }
  }

  async function chooseEmotionModel(model: EmotionModel) {
    setError(null);
    setEmotionBusy(true);
    try {
      setState(await api.setEmotionModel(projectId, model));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The emotion model could not be saved.");
    } finally {
      setEmotionBusy(false);
    }
  }

  async function chooseEnglishWords(policy: EnglishWords) {
    setError(null);
    setSpeechBusy(true);
    try {
      setState(await api.setEnglishWords(projectId, policy));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The setting could not be saved.");
    } finally {
      setSpeechBusy(false);
    }
  }

  async function reloadState() {
    try {
      setState(await api.getVoiceState(projectId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The voice state could not be loaded.");
    }
  }

  const runScenes = useCallback(
    async (force: boolean) => {
      if (!state) return;
      const targets = state.scenes.filter((scene) => force || scene.status !== "ready");
      setError(null);
      setFailures([]);
      const problems: string[] = [];
      try {
        for (const [index, scene] of targets.entries()) {
          setProgress(`Generating scene ${index + 1} of ${targets.length}: ${scene.title}`);
          const result = await api.generateVoice(projectId, { scene_id: scene.scene_id, force });
          setState(result.state);
          problems.push(...result.failures.map((failure) => `${failure.segment_id}: ${failure.error}`));
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Voice generation failed.");
      } finally {
        setFailures(problems);
        setProgress(null);
      }
    },
    [state, projectId],
  );

  async function regenerate(segment: VoiceSegment) {
    setError(null);
    setFailures([]);
    setSegmentBusy(true);
    try {
      const result = await api.regenerateSegment(projectId, segment.id);
      setState(result.state);
      setFailures(result.failures.map((failure) => `${failure.segment_id}: ${failure.error}`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The segment could not be generated.");
    } finally {
      setSegmentBusy(false);
    }
  }

  // The adjust form shows its own error, so a failure is thrown to it.
  async function saveOverrides(segment: VoiceSegment, overrides: SegmentOverrides) {
    setState(await api.setSegmentOverrides(projectId, segment.id, overrides));
  }

  if (!state) {
    return error ? (
      <p role="alert" className="border border-black px-4 py-3 text-sm">
        {error}
      </p>
    ) : (
      <p className="text-neutral-500" role="status">
        Loading voice
      </p>
    );
  }

  const outstanding = state.scenes.filter((scene) => scene.status !== "ready").length;

  return (
    <div className="space-y-10">
      <div className="space-y-6">
        <div className="max-w-md">
          <Field
            label="Narrator voice"
            htmlFor="voice-select"
            hint={`Showing ${project.language === "bn" ? "Bengali" : "English"} voices. It also speaks every character who has no voice of their own.`}
          >
            <Select
              id="voice-select"
              value={project.voice_id ?? ""}
              disabled={busy || voices === null}
              onChange={(event) => void chooseVoice(event.target.value)}
            >
              <option value="">Choose a voice</option>
              {languageVoices.map((voice) => (
                <option key={voice.id} value={voice.id}>
                  {voice.label}
                  {voice.verified ? "" : " (not benchmarked)"}
                </option>
              ))}
            </Select>
          </Field>
        </div>

        {selected ? (
          <div className="max-w-prose space-y-1 text-sm text-neutral-600">
            {selected.engine === "placeholder" ? (
              <p className="font-medium text-black">
                This voice plays tones, not speech. Use it only to try the pipeline.
              </p>
            ) : !selected.verified ? (
              <p className="font-medium text-black">
                This voice is not verified yet. Listen to it in Test a voice below, and check its pronunciation before using it in a video.
              </p>
            ) : null}
            {selected.native_emotion ? (
              <p>This voice acts the emotion itself, so its speed and pitch are not bent afterwards.</p>
            ) : null}
            {selected.license ? <p>License: {selected.license}</p> : null}
          </div>
        ) : null}

        <CastPanel
          projectId={projectId}
          cast={state.cast}
          voices={languageVoices}
          disabled={busy || voices === null}
          onChoose={(id, voice) => void chooseCastVoice(id, voice)}
          onApply={(assignments) => void applyCast(assignments)}
        />

        <VoiceTestPanel
          voices={languageVoices}
          preferredId={project.voice_id}
          disabled={busy || voices === null}
          onRated={() => void api.listVoices().then(setVoices).catch((err: Error) => setError(err.message))}
        />

        {project.language === "bn" ? (
          <SpeechPanel
            projectId={projectId}
            policy={state.english_words}
            disabled={busy}
            onPolicyChange={(policy) => void chooseEnglishWords(policy)}
            onDictionarySaved={() => void reloadState()}
          />
        ) : null}

        <EmotionPanel
          projectId={projectId}
          model={state.emotion_model}
          disabled={busy}
          refreshKey={`${state.voice_id ?? ""}|${state.scenes.map((scene) => scene.status).join(",")}|${state.cast
            .map((member) => member.voice_id ?? "")
            .join(",")}`}
          onChange={(model) => void chooseEmotionModel(model)}
        />

        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => void runScenes(false)} disabled={busy || !canGenerate || outstanding === 0}>
            {outstanding === 0 ? "All narration is ready" : "Generate narration"}
          </Button>
          <Button variant="secondary" onClick={() => void runScenes(true)} disabled={busy || !canGenerate}>
            Regenerate all
          </Button>
          {state.ready ? (
            <a href={files.subtitles(project.id)} download="captions.srt" className={buttonClasses("secondary")}>
              Download subtitles
            </a>
          ) : null}
        </div>
        {blocker ? <p className="text-sm text-neutral-600">{blocker}</p> : null}
        {state.total_duration_seconds !== null ? (
          <p className="text-sm text-neutral-600">Total narration length {seconds(state.total_duration_seconds)}.</p>
        ) : null}
        {state.qa_summary.fail + state.qa_summary.warn > 0 ? (
          <p role="status" className="border border-neutral-300 px-4 py-3 text-sm">
            Audio check:{" "}
            {state.qa_summary.fail > 0 ? `${state.qa_summary.fail} line(s) with a problem` : ""}
            {state.qa_summary.fail > 0 && state.qa_summary.warn > 0 ? ", " : ""}
            {state.qa_summary.warn > 0 ? `${state.qa_summary.warn} to check` : ""}. Listen to them below; a line
            that sounds wrong can be generated again.
          </p>
        ) : null}

        {progress ? <ProgressLine label={progress} /> : null}
        {error ? (
          <p role="alert" className="border border-black px-4 py-3 text-sm">
            {error}
          </p>
        ) : null}
        {failures.length > 0 ? (
          <div role="status" className="space-y-2 border border-neutral-300 px-4 py-3 text-sm">
            <p className="font-medium">Some segments failed. Fix the text or try again.</p>
            <ul className="list-disc space-y-1 pl-5 text-neutral-700">
              {failures.map((failure) => (
                <li key={failure}>{failure}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>

      <ol className="divide-y divide-neutral-200 border-y border-neutral-200">
        {state.scenes.map((scene, index) => (
          <li key={scene.scene_id} className="space-y-2 py-8">
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
              <h3 className="text-lg font-semibold">
                Scene {index + 1}: {scene.title}
              </h3>
              <p className="text-sm text-neutral-600">
                {SCENE_STATUS[scene.status]}
                {scene.duration_seconds !== null ? `, ${seconds(scene.duration_seconds)}` : ""}
              </p>
            </div>
            {scene.status === "ready" ? (
              <div className="space-y-1 pt-2">
                <p className="text-sm text-neutral-500">Scene narration with pauses</p>
                <audio
                  controls
                  preload="none"
                  className="h-10 w-full"
                  src={files.sceneAudio(project.id, scene.scene_id, sceneVersion(scene))}
                />
              </div>
            ) : null}
            <ul className="divide-y divide-neutral-100">
              {scene.segments.map((segment) => (
                <SegmentRow
                  key={segment.id}
                  projectId={project.id}
                  segment={segment}
                  speaker={segment.kind === "narration" ? "Narrator" : (names.get(segment.speaker_id) ?? segment.speaker_id)}
                  busy={busy}
                  canGenerate={canGenerate}
                  onRegenerate={(item) => void regenerate(item)}
                  onSaveOverrides={saveOverrides}
                />
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}
