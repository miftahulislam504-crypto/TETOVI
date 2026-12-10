"use client";

import { useCallback, useEffect, useState } from "react";
import type { ChangeEvent } from "react";
import { CoverageSummary, SceneCoveragePanel } from "@/components/coverage-report";
import { ProgressLine } from "@/components/progress-line";
import { Button, buttonClasses } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/fields";
import { api, files } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatSeconds, humanize } from "@/lib/format";
import type { AspectRatio } from "@/types/story";
import type { Project } from "@/types/project";
import type {
  AssetKind,
  CharacterLook,
  SceneVisual,
  VisualAsset,
  VisualCatalog,
  VisualChoices,
  VisualState,
  VisualStatus,
} from "@/types/visual";

const STATUS: Record<VisualStatus, string> = {
  pending: "Not generated",
  ready: "Ready",
  stale: "Outdated",
  failed: "Failed",
};

const FRAME_BOX: Record<AspectRatio, string> = {
  "16:9": "aspect-video w-full lg:w-[30rem]",
  "9:16": "aspect-[9/16] w-56",
  "1:1": "aspect-square w-72",
};

const MAX_UPLOAD_BYTES = 6 * 1024 * 1024;
const ACCEPTED_TYPES = "image/png,image/jpeg,image/webp";
const MAX_PROPS = 3;

type View = "start" | "end" | "motion";
const VIEWS: { id: View; label: string }[] = [
  { id: "start", label: "Start" },
  { id: "end", label: "End" },
  { id: "motion", label: "Motion" },
];

function FramePreview({ projectId, scene, ratio }: { projectId: string; scene: SceneVisual; ratio: AspectRatio }) {
  const [view, setView] = useState<View>("start");
  const [loaded, setLoaded] = useState(false);
  const src = files.frameSvg(projectId, scene.scene_id, {
    progress: view === "end" ? 1 : 0,
    animated: view === "motion",
    version: scene.version,
  });

  // A new picture fades in rather than popping in.
  useEffect(() => setLoaded(false), [src]);

  return (
    <div className="space-y-3">
      <div className={cn("relative overflow-hidden border border-neutral-300 bg-neutral-100", FRAME_BOX[ratio])}>
        {/* The frame is an SVG drawn by the API, so next/image has nothing to optimise. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt={`Frame of scene: ${scene.title}`}
          onLoad={() => setLoaded(true)}
          className={cn("absolute inset-0 h-full w-full object-cover transition-opacity duration-500", loaded ? "opacity-100" : "opacity-0")}
        />
      </div>
      <div className="flex items-center justify-between gap-4">
        <div role="group" aria-label="Frame view" className="inline-flex overflow-hidden rounded-full border border-black">
          {VIEWS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              aria-pressed={view === id}
              onClick={() => setView(id)}
              className={cn(
                "px-4 py-1.5 text-sm transition-colors duration-200",
                view === id ? "bg-black text-white" : "bg-white text-black hover:bg-neutral-100",
              )}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="text-sm text-neutral-500">{view === "motion" ? "Loops, fading between plays" : "Still frame"}</p>
      </div>
    </div>
  );
}

function UploadButton({ label, disabled, onFile }: { label: string; disabled: boolean; onFile: (file: File) => void }) {
  function handle(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // so the same file can be chosen again
    if (file) onFile(file);
  }
  return (
    <label className={cn(buttonClasses("secondary", "sm"), "cursor-pointer", disabled && "pointer-events-none opacity-40")}>
      {label}
      <input type="file" accept={ACCEPTED_TYPES} className="sr-only" disabled={disabled} onChange={handle} />
    </label>
  );
}

interface CharacterDraft {
  expression: string;
  pose: string;
  facing: string;
  asset: string;
}

interface Draft {
  background: string;
  autoProps: boolean;
  props: string[];
  weather: string;
  order: string[];
  characters: Record<string, CharacterDraft>;
}

function draftFrom(scene: SceneVisual): Draft {
  const o = scene.overrides;
  const characters: Record<string, CharacterDraft> = {};
  for (const person of scene.characters) {
    const chosen = o.characters?.[person.id];
    characters[person.id] = {
      expression: chosen?.expression ?? "",
      pose: chosen?.pose ?? "",
      facing: chosen?.facing ?? "",
      asset: chosen?.asset ?? "",
    };
  }
  return {
    background: o.background ?? "",
    autoProps: o.props === undefined,
    props: o.props ?? scene.props.map((prop) => prop.id),
    weather: o.weather ?? "",
    order: scene.characters.map((person) => person.id),
    characters,
  };
}

function choicesFrom(draft: Draft, storyboardOrder: string[]): VisualChoices {
  const choices: VisualChoices = {};
  if (draft.background) choices.background = draft.background;
  if (!draft.autoProps) choices.props = draft.props;
  if (draft.weather) choices.weather = draft.weather;
  if (draft.order.join("|") !== storyboardOrder.join("|")) choices.order = draft.order;
  const characters: NonNullable<VisualChoices["characters"]> = {};
  for (const [id, value] of Object.entries(draft.characters)) {
    const entry = Object.fromEntries(Object.entries(value).filter(([, text]) => text !== ""));
    if (Object.keys(entry).length > 0) characters[id] = entry;
  }
  if (Object.keys(characters).length > 0) choices.characters = characters;
  return choices;
}

function LookEditor({
  projectId,
  scene,
  catalog,
  assets,
  storyboardOrder,
  onSave,
  onAssetsChanged,
  onClose,
  disabled,
}: {
  projectId: string;
  scene: SceneVisual;
  catalog: VisualCatalog;
  assets: VisualAsset[];
  storyboardOrder: string[];
  onSave: (choices: VisualChoices) => Promise<void>;
  onAssetsChanged: () => Promise<void>;
  onClose: () => void;
  disabled: boolean;
}) {
  const [draft, setDraft] = useState<Draft>(() => draftFrom(scene));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const busy = saving || disabled;
  const names = new Map(scene.characters.map((person) => [person.id, person.name]));
  const backgrounds = assets.filter((asset) => asset.kind === "background");
  const characterImages = assets.filter((asset) => asset.kind === "character");

  function change(patch: Partial<Draft>) {
    setDraft((current) => ({ ...current, ...patch }));
  }

  function changeCharacter(id: string, patch: Partial<CharacterDraft>) {
    setDraft((current) => ({ ...current, characters: { ...current.characters, [id]: { ...current.characters[id], ...patch } } }));
  }

  function move(id: string, step: -1 | 1) {
    const order = [...draft.order];
    const from = order.indexOf(id);
    const to = from + step;
    if (to < 0 || to >= order.length) return;
    [order[from], order[to]] = [order[to], order[from]];
    change({ order });
  }

  function toggleProp(id: string) {
    const has = draft.props.includes(id);
    if (!has && draft.props.length >= MAX_PROPS) return;
    change({ props: has ? draft.props.filter((item) => item !== id) : [...draft.props, id] });
  }

  async function upload(kind: AssetKind, file: File, apply: (assetId: string) => void) {
    setError(null);
    if (file.size > MAX_UPLOAD_BYTES) {
      setError("That image is larger than 6 MB.");
      return;
    }
    if (!ACCEPTED_TYPES.split(",").includes(file.type)) {
      setError("Use a PNG, JPEG or WebP image.");
      return;
    }
    setSaving(true);
    try {
      const asset = await api.uploadVisualAsset(projectId, kind, file);
      await onAssetsChanged();
      apply(asset.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The image could not be uploaded.");
    } finally {
      setSaving(false);
    }
  }

  async function removeImage(assetId: string, clear: () => void) {
    if (!window.confirm("Remove this uploaded image from the project? Scenes that use it go back to the automatic look.")) return;
    setError(null);
    setSaving(true);
    try {
      await api.deleteVisualAsset(projectId, assetId);
      await onAssetsChanged();
      clear();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The image could not be removed.");
    } finally {
      setSaving(false);
    }
  }

  async function submit(choices: VisualChoices, close = true) {
    setError(null);
    setSaving(true);
    try {
      await onSave(choices);
      if (close) onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The look could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  const customBackground = draft.background.startsWith("custom:") ? draft.background.slice("custom:".length) : null;

  return (
    <div className="space-y-6 border border-neutral-300 p-4 sm:p-6">
      <p className="text-sm text-neutral-600">
        Leave a choice on Automatic to let the scene text decide. Saving marks the frame as outdated until it is generated again.
      </p>

      <div className="grid gap-6 sm:grid-cols-2">
        <div className="space-y-3">
          <Field label="Background" htmlFor={`${scene.scene_id}-background`}>
            <Select
              id={`${scene.scene_id}-background`}
              value={draft.background}
              disabled={busy}
              onChange={(event) => change({ background: event.target.value })}
            >
              <option value="">Automatic</option>
              {catalog.backgrounds.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
              {backgrounds.map((asset) => (
                <option key={asset.id} value={`custom:${asset.id}`}>
                  Uploaded: {asset.filename}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex flex-wrap items-center gap-3">
            <UploadButton
              label="Upload background"
              disabled={busy}
              onFile={(file) => void upload("background", file, (assetId) => change({ background: `custom:${assetId}` }))}
            />
            {customBackground ? (
              <Button
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => void removeImage(customBackground, () => change({ background: "" }))}
              >
                Remove uploaded image
              </Button>
            ) : null}
          </div>
        </div>

        <Field label="Weather" htmlFor={`${scene.scene_id}-weather`}>
          <Select
            id={`${scene.scene_id}-weather`}
            value={draft.weather}
            disabled={busy}
            onChange={(event) => change({ weather: event.target.value })}
          >
            <option value="">Automatic</option>
            {catalog.weather.map((kind) => (
              <option key={kind} value={kind}>
                {humanize(kind)}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      <fieldset className="space-y-3" disabled={busy}>
        <legend className="text-sm font-medium">Props</legend>
        <label className="flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            checked={draft.autoProps}
            onChange={(event) => change({ autoProps: event.target.checked })}
            className="h-4 w-4 accent-black"
          />
          Choose from the scene text
        </label>
        {!draft.autoProps ? (
          <div className="space-y-2">
            <ul className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-5">
              {catalog.props.map((prop) => {
                const checked = draft.props.includes(prop.id);
                return (
                  <li key={prop.id}>
                    <label className="flex items-center gap-3 text-sm">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={!checked && draft.props.length >= MAX_PROPS}
                        onChange={() => toggleProp(prop.id)}
                        className="h-4 w-4 accent-black"
                      />
                      {prop.label}
                    </label>
                  </li>
                );
              })}
            </ul>
            <p className="text-sm text-neutral-500">Up to {MAX_PROPS} props.</p>
          </div>
        ) : null}
      </fieldset>

      {draft.order.length > 0 ? (
        <div className="space-y-3">
          <p className="text-sm font-medium">Characters, left to right</p>
          <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
            {draft.order.map((id, position) => {
              const value = draft.characters[id];
              const assetId = value.asset;
              return (
                <li key={id} className="space-y-3 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <p className="font-medium">{names.get(id) ?? id}</p>
                    <div className="flex gap-2">
                      <Button size="sm" variant="ghost" disabled={busy || position === 0} onClick={() => move(id, -1)}>
                        Move left
                      </Button>
                      <Button size="sm" variant="ghost" disabled={busy || position === draft.order.length - 1} onClick={() => move(id, 1)}>
                        Move right
                      </Button>
                    </div>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-3">
                    {(
                      [
                        ["expression", "Expression", catalog.expressions],
                        ["pose", "Pose", catalog.poses],
                        ["facing", "Facing", catalog.facings],
                      ] as const
                    ).map(([key, label, options]) => (
                      <Field key={key} label={label} htmlFor={`${scene.scene_id}-${id}-${key}`}>
                        <Select
                          id={`${scene.scene_id}-${id}-${key}`}
                          value={value[key]}
                          disabled={busy}
                          onChange={(event) => changeCharacter(id, { [key]: event.target.value })}
                        >
                          <option value="">Automatic</option>
                          {options.map((option) => (
                            <option key={option} value={option}>
                              {humanize(option)}
                            </option>
                          ))}
                        </Select>
                      </Field>
                    ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <label htmlFor={`${scene.scene_id}-${id}-image`} className="text-sm text-neutral-600">
                      Image
                    </label>
                    <Select
                      id={`${scene.scene_id}-${id}-image`}
                      className="w-auto min-w-48"
                      value={assetId}
                      disabled={busy}
                      onChange={(event) => changeCharacter(id, { asset: event.target.value })}
                    >
                      <option value="">Drawn character</option>
                      {characterImages.map((asset) => (
                        <option key={asset.id} value={asset.id}>
                          Uploaded: {asset.filename}
                        </option>
                      ))}
                    </Select>
                    <UploadButton
                      label="Upload image"
                      disabled={busy}
                      onFile={(file) => void upload("character", file, (newId) => changeCharacter(id, { asset: newId }))}
                    />
                    {assetId ? (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void removeImage(assetId, () => changeCharacter(id, { asset: "" }))}>
                        Remove uploaded image
                      </Button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-3">
        <Button size="sm" onClick={() => void submit(choicesFrom(draft, storyboardOrder))} disabled={busy}>
          {saving ? "Saving" : "Save"}
        </Button>
        <Button size="sm" variant="secondary" onClick={() => void submit({})} disabled={busy}>
          Reset to automatic
        </Button>
        <Button size="sm" variant="ghost" onClick={onClose} disabled={saving}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

function describeLook(look: CharacterLook): string {
  const p = look.profile;
  const parts = [humanize(p.age_class), p.hair_style === "bald" ? "bald" : `${p.hair_style} hair`, p.outfit];
  if (p.beard) parts.push("beard");
  if (p.glasses) parts.push("glasses");
  if (p.hat) parts.push("hat");
  return parts.join(", ");
}

function Swatch({ color, label }: { color: string; label: string }) {
  return <span title={label} aria-label={label} className="inline-block h-4 w-4 border border-black" style={{ backgroundColor: color }} />;
}

function SceneRow({
  index,
  scene,
  projectId,
  ratio,
  catalog,
  assets,
  storyboardOrder,
  pngAvailable,
  busy,
  onSave,
  onAssetsChanged,
  onGenerate,
}: {
  index: number;
  scene: SceneVisual;
  projectId: string;
  ratio: AspectRatio;
  catalog: VisualCatalog;
  assets: VisualAsset[];
  storyboardOrder: string[];
  pngAvailable: boolean;
  busy: boolean;
  onSave: (choices: VisualChoices) => Promise<void>;
  onAssetsChanged: () => Promise<void>;
  onGenerate: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [placeError, setPlaceError] = useState<string | null>(null);
  const personNames = Object.fromEntries(scene.characters.map((person) => [person.id, person.name]));
  const details: [string, string][] = [
    ["Background", `${scene.background.label}${scene.background.source === "auto" ? " (automatic)" : ""}`],
    ["Props", scene.props.length > 0 ? scene.props.map((prop) => prop.label).join(", ") : "None"],
    ["Weather", humanize(scene.weather)],
    ["Camera", `${humanize(scene.camera)}, ${formatSeconds(scene.duration_seconds)}`],
    ["Transition in", scene.transition_in.type === "cut" ? "Cut" : `${humanize(scene.transition_in.type)}, ${scene.transition_in.seconds} s`],
    ["Transition out", scene.transition_out.type === "cut" ? "Cut" : `${humanize(scene.transition_out.type)}, ${scene.transition_out.seconds} s`],
  ];

  return (
    <li className="space-y-6 py-8">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className="text-lg font-semibold">
          Scene {index + 1}: {scene.title}
        </h3>
        <p className="text-sm text-neutral-600">{STATUS[scene.status]}</p>
      </div>

      <div className="flex flex-col gap-8 lg:flex-row">
        <FramePreview projectId={projectId} scene={scene} ratio={ratio} />
        <div className="min-w-0 flex-1 space-y-5">
          <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
            {details.map(([term, value]) => (
              <div key={term} className="contents">
                <dt className="text-neutral-500">{term}</dt>
                <dd>{value}</dd>
              </div>
            ))}
            <div className="contents">
              <dt className="text-neutral-500">Characters</dt>
              <dd>
                {scene.characters.length === 0
                  ? "None"
                  : scene.characters.map((person) => `${person.name} (${humanize(person.expression).toLowerCase()})`).join(", ")}
              </dd>
            </div>
          </dl>

          {scene.coverage ? (
            <SceneCoveragePanel
              coverage={scene.coverage}
              names={personNames}
              busy={busy}
              onChoosePlace={(backgroundId) => {
                setPlaceError(null);
                onSave({ ...scene.overrides, background: backgroundId }).catch((err: unknown) =>
                  setPlaceError(err instanceof Error ? err.message : "The picture could not be changed."),
                );
              }}
            />
          ) : null}
          {placeError ? (
            <p role="alert" className="border border-black px-4 py-3 text-sm">
              {placeError}
            </p>
          ) : null}

          {scene.status === "failed" && scene.error ? (
            <p role="alert" className="border border-black px-4 py-3 text-sm">
              {scene.error}
            </p>
          ) : null}
          {scene.warnings.map((warning) => (
            <p key={warning} role="status" className="border border-neutral-300 px-4 py-3 text-sm">
              {warning}
            </p>
          ))}

          {editing ? null : (
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" variant="secondary" onClick={onGenerate} disabled={busy}>
                {scene.status === "ready" ? "Regenerate frame" : "Generate frame"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(true)} disabled={busy}>
                Edit look
              </Button>
              {scene.status === "ready" ? (
                <>
                  <a
                    href={files.frameSvg(projectId, scene.scene_id, { version: scene.version })}
                    target="_blank"
                    rel="noreferrer"
                    className={buttonClasses("ghost", "sm")}
                  >
                    Open SVG
                  </a>
                  {scene.has_png ? (
                    <a href={files.framePng(projectId, scene.scene_id, scene.version)} target="_blank" rel="noreferrer" className={buttonClasses("ghost", "sm")}>
                      Open PNG
                    </a>
                  ) : null}
                </>
              ) : null}
            </div>
          )}
          {!pngAvailable && !editing ? (
            <p className="text-sm text-neutral-500">PNG files are not made on this server. The SVG frame is complete.</p>
          ) : null}
        </div>
      </div>

      {editing ? (
        <LookEditor
          projectId={projectId}
          scene={scene}
          catalog={catalog}
          assets={assets}
          storyboardOrder={storyboardOrder}
          disabled={busy}
          onSave={onSave}
          onAssetsChanged={onAssetsChanged}
          onClose={() => setEditing(false)}
        />
      ) : null}
    </li>
  );
}

interface Props {
  project: Project;
}

export function VisualStudio({ project }: Props) {
  const [state, setState] = useState<VisualState | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [failures, setFailures] = useState<string[]>([]);
  const busy = progress !== null;
  const projectId = project.id;

  const reload = useCallback(async () => {
    setState(await api.getVisualState(projectId));
  }, [projectId]);

  // Reload whenever the project changes: a storyboard edit can make frames outdated.
  useEffect(() => {
    let active = true;
    api
      .getVisualState(projectId)
      .then((data) => active && setState(data))
      .catch((err: Error) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, [projectId, project.updated_at]);

  const run = useCallback(
    async (force: boolean, only?: string) => {
      if (!state) return;
      const targets = state.scenes.filter((scene) => (only ? scene.scene_id === only : force || scene.status !== "ready"));
      setError(null);
      setFailures([]);
      const problems: string[] = [];
      try {
        for (const [index, scene] of targets.entries()) {
          setProgress(`Drawing scene ${index + 1} of ${targets.length}: ${scene.title}`);
          const result = await api.generateVisuals(projectId, { scene_id: scene.scene_id, force: force || Boolean(only) });
          setState(result.state);
          problems.push(...result.failures.map((failure) => `${failure.scene_id}: ${failure.error}`));
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Frame generation failed.");
      } finally {
        setFailures(problems);
        setProgress(null);
      }
    },
    [state, projectId],
  );

  // The editor shows its own errors, so a failure is thrown to it.
  async function saveChoices(sceneId: string, choices: VisualChoices) {
    setState(await api.setSceneVisual(projectId, sceneId, choices));
  }

  if (!state) {
    return error ? (
      <p role="alert" className="border border-black px-4 py-3 text-sm">
        {error}
      </p>
    ) : (
      <p className="text-neutral-500" role="status">
        Loading visuals
      </p>
    );
  }

  const outstanding = state.scenes.filter((scene) => scene.status !== "ready").length;
  const storyboardScenes = new Map((project.storyboard?.scenes ?? []).map((scene) => [scene.id, scene.characters_present]));

  return (
    <div className="space-y-10">
      <div className="space-y-6">
        {state.coverage ? <CoverageSummary coverage={state.coverage} /> : null}
        {state.characters.length > 0 ? (
          <div className="space-y-3">
            <p className="max-w-prose text-sm text-neutral-600">
              Each character keeps one look in every scene. To change a look, edit the character in the storyboard.
            </p>
            <ul className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2">
              {state.characters.map((look) => (
                <li key={look.id} className="flex items-center gap-3">
                  <span className="flex gap-1">
                    <Swatch color={look.profile.top_color} label="Top" />
                    <Swatch color={look.profile.bottom_color} label="Bottom" />
                    <Swatch color={look.profile.hair_color} label="Hair" />
                  </span>
                  <span>
                    <span className="font-medium">{look.name}</span>
                    <span className="text-neutral-600">: {describeLook(look)}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => void run(false)} disabled={busy || outstanding === 0}>
            {outstanding === 0 ? "All frames are ready" : "Generate frames"}
          </Button>
          <Button variant="secondary" onClick={() => void run(true)} disabled={busy}>
            Regenerate all
          </Button>
        </div>
        <p className="text-sm text-neutral-600">
          {state.scenes.length - outstanding} of {state.scenes.length} frames ready. Previews are always current; generating
          writes the files the video render uses.
        </p>

        {progress ? <ProgressLine label={progress} /> : null}
        {error ? (
          <p role="alert" className="border border-black px-4 py-3 text-sm">
            {error}
          </p>
        ) : null}
        {failures.length > 0 ? (
          <div role="status" className="space-y-2 border border-neutral-300 px-4 py-3 text-sm">
            <p className="font-medium">Some frames failed. Try again.</p>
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
          <SceneRow
            key={scene.scene_id}
            index={index}
            scene={scene}
            projectId={projectId}
            ratio={project.aspect_ratio}
            catalog={state.catalog}
            assets={state.assets}
            storyboardOrder={storyboardScenes.get(scene.scene_id) ?? scene.characters.map((person) => person.id)}
            pngAvailable={state.png_available}
            busy={busy}
            onSave={(choices) => saveChoices(scene.scene_id, choices)}
            onAssetsChanged={reload}
            onGenerate={() => void run(true, scene.scene_id)}
          />
        ))}
      </ol>
    </div>
  );
}
