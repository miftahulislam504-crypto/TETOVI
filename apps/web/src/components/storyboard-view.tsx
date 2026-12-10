"use client";

import { useEffect, useState } from "react";
import { CharacterEditor } from "@/components/character-editor";
import { SceneEditor } from "@/components/scene-editor";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/fields";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatSeconds, humanize } from "@/lib/format";
import type { AspectRatio, Character, Scene, Story } from "@/types/story";

// Full class names so Tailwind can see them.
const FRAME_SIZE: Record<AspectRatio, string> = {
  "16:9": "aspect-video w-full sm:w-72",
  "9:16": "aspect-[9/16] w-40",
  "1:1": "aspect-square w-56",
};

function Frame({ scene, number, ratio }: { scene: Scene; number: number; ratio: AspectRatio }) {
  return (
    <div className={cn("flex shrink-0 flex-col justify-between bg-black p-4 text-white", FRAME_SIZE[ratio])}>
      <p className="text-sm text-neutral-400">Scene {number}</p>
      <div className="space-y-1">
        <p className="font-medium leading-snug">{scene.location}</p>
        <p className="text-xs text-neutral-400">{humanize(scene.time_of_day)}</p>
        <p className="text-xs text-neutral-400">{humanize(scene.camera)}</p>
      </div>
    </div>
  );
}

/** The director's tags for a scene, as small labels. A place the engine could not name is shown, never hidden. */
function Tags({ scene }: { scene: Scene }) {
  const d = scene.direction;
  if (!d) return null;
  const flagged = d.flags.filter((flag) => flag.startsWith("review:"));
  const chip = "rounded border border-neutral-300 px-2 py-0.5 text-xs text-neutral-700";
  return (
    <div className="flex flex-wrap gap-2">
      <span className={cn(chip, d.location === "unknown" && "border-black font-semibold text-black")}>
        {d.location === "unknown" ? "Place not known" : `Place: ${humanize(d.location)}`}
        {d.sources.location === "hint" ? " (from your direction)" : ""}
      </span>
      {d.props.map((prop) => (
        <span key={prop} className={chip}>
          {humanize(prop)}
        </span>
      ))}
      {d.characters
        .filter((c) => c.pose !== "unknown")
        .map((c) => (
          <span key={c.id} className={chip}>
            {c.id}: {humanize(c.pose)}
          </span>
        ))}
      {d.metaphor ? <span className={chip}>Image: {humanize(d.metaphor)}</span> : null}
      {flagged.length > 0 ? (
        <span className={cn(chip, "border-black font-semibold text-black")}>Needs review ({flagged.length})</span>
      ) : null}
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-2">
      <dt className="text-neutral-500">{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

interface Props {
  story: Story;
  ratio: AspectRatio;
  /** When these are given, the storyboard becomes editable. Throw to report a failed save. */
  onSaveScene?: (scene: Scene) => Promise<void>;
  onSaveCharacter?: (character: Character) => Promise<void>;
  /** Phase 14. When given, scenes can be added after a scene, deleted and moved. Throw to report a failure. */
  onAddScene?: (narration: string, title: string, after: string) => Promise<void>;
  onDeleteScene?: (sceneId: string) => Promise<void>;
  onMoveScene?: (sceneId: string, direction: "up" | "down") => Promise<void>;
}

type Editing = { kind: "scene" | "character"; id: string } | null;

export function StoryboardView({
  story,
  ratio,
  onSaveScene,
  onSaveCharacter,
  onAddScene,
  onDeleteScene,
  onMoveScene,
}: Props) {
  const [editing, setEditing] = useState<Editing>(null);
  // Scene structure: which scene a new scene is being written after, which one is asked "delete?", and what failed.
  const [adding, setAdding] = useState<string | null>(null);
  const [draft, setDraft] = useState({ narration: "", title: "" });
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [structureError, setStructureError] = useState<string | null>(null);
  const names = new Map(story.characters.map((c) => [c.id, c.name]));
  const [places, setPlaces] = useState<{ id: string; label: string }[] | undefined>(undefined);
  const hasDirection = story.scenes.some((scene) => scene.direction);

  // The list of places is only needed to edit a scene that carries the engine's tags.
  useEffect(() => {
    if (!onSaveScene || !hasDirection) return;
    api.vocabulary().then((vocab) => setPlaces(vocab.locations)).catch(() => setPlaces(undefined));
  }, [onSaveScene, hasDirection]);

  async function saveScene(scene: Scene) {
    await onSaveScene?.(scene);
    setEditing(null);
  }

  async function saveCharacter(character: Character) {
    await onSaveCharacter?.(character);
    setEditing(null);
  }

  /** Run one change to the scene list; a failure is shown above the list and nothing else is touched. */
  async function change(action: () => Promise<void>) {
    setBusy(true);
    setStructureError(null);
    try {
      await action();
      return true;
    } catch (err) {
      setStructureError(err instanceof Error ? err.message : "The change could not be made.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submitNewScene(after: string) {
    const ok = await change(async () => onAddScene?.(draft.narration.trim(), draft.title.trim(), after));
    if (ok) {
      setAdding(null);
      setDraft({ narration: "", title: "" });
    }
  }

  async function confirmDelete(sceneId: string) {
    const ok = await change(async () => onDeleteScene?.(sceneId));
    if (ok) setConfirming(null);
  }

  return (
    <div className="space-y-14">
      <section className="space-y-3">
        <h3 className="text-xl font-semibold">{story.title}</h3>
        <p className="max-w-prose font-serif leading-relaxed text-neutral-800">{story.summary}</p>
      </section>

      {story.characters.length > 0 ? (
        <section className="space-y-2">
          <h3 className="text-xl font-semibold">Characters</h3>
          <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
            {story.characters.map((character) => {
              const isEditing = editing?.kind === "character" && editing.id === character.id;
              return (
                <li key={character.id} className="py-4">
                  {isEditing ? (
                    <CharacterEditor
                      character={character}
                      onSave={saveCharacter}
                      onCancel={() => setEditing(null)}
                    />
                  ) : (
                    <div className="grid gap-1 sm:grid-cols-[12rem_1fr] sm:gap-6">
                      <div>
                        <p className="font-semibold">{character.name}</p>
                        <p className="text-sm text-neutral-500">
                          {[character.role, character.age_description].filter(Boolean).join(", ")}
                        </p>
                      </div>
                      <div className="space-y-3">
                        <p className="text-sm leading-relaxed text-neutral-700">{character.appearance}</p>
                        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
                          {character.hair ? <Meta label="Hair" value={character.hair} /> : null}
                          {character.clothing ? <Meta label="Clothing" value={character.clothing} /> : null}
                          {character.colors.length > 0 ? (
                            <Meta label="Colors" value={character.colors.join(", ")} />
                          ) : null}
                          {character.distinctive_features ? (
                            <Meta label="Features" value={character.distinctive_features} />
                          ) : null}
                        </dl>
                        {onSaveCharacter ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="px-0"
                            onClick={() => setEditing({ kind: "character", id: character.id })}
                          >
                            Edit character
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      <section className="space-y-2">
        <h3 className="text-xl font-semibold">Scenes</h3>
        {structureError ? (
          <p role="alert" className="border border-black px-4 py-3 text-sm">
            {structureError}
          </p>
        ) : null}
        <ol className="divide-y divide-neutral-200 border-y border-neutral-200">
          {story.scenes.map((scene, index) => {
            const isEditing = editing?.kind === "scene" && editing.id === scene.id;
            return (
              <li key={scene.id} className="flex flex-col gap-6 py-8 sm:flex-row">
                <Frame scene={scene} number={index + 1} ratio={ratio} />
                {isEditing ? (
                  <SceneEditor
                    scene={scene}
                    places={places}
                    characters={story.characters}
                    onSave={saveScene}
                    onCancel={() => setEditing(null)}
                  />
                ) : (
                  <div className="min-w-0 flex-1 space-y-4">
                    <h4 className="text-lg font-semibold">{scene.title}</h4>
                    {scene.narration ? (
                      <p className="font-serif leading-relaxed text-neutral-900">{scene.narration}</p>
                    ) : null}
                    {scene.dialogue.length > 0 ? (
                      <ul className="space-y-2">
                        {scene.dialogue.map((line, i) => (
                          <li key={i} className="font-serif leading-relaxed">
                            <span className="font-sans text-sm font-semibold">
                              {names.get(line.character_id) ?? line.character_id}
                            </span>{" "}
                            {line.text}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                    <p className="text-sm leading-relaxed text-neutral-600">{scene.visual_description}</p>
                    <Tags scene={scene} />
                    <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
                      <Meta label="Emotion" value={humanize(scene.emotion)} />
                      <Meta label="Mood" value={humanize(scene.mood)} />
                      <Meta label="Length" value={formatSeconds(scene.estimated_duration_seconds)} />
                      <Meta label="Transition" value={humanize(scene.transition)} />
                    </dl>
                    <div className="flex flex-wrap items-center gap-2">
                      {onSaveScene ? (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setEditing({ kind: "scene", id: scene.id })}
                        >
                          Edit scene
                        </Button>
                      ) : null}
                      {onMoveScene ? (
                        <>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={`Move up scene ${index + 1}`}
                            disabled={busy || index === 0}
                            onClick={() => void change(async () => onMoveScene(scene.id, "up"))}
                          >
                            Move up
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={`Move down scene ${index + 1}`}
                            disabled={busy || index === story.scenes.length - 1}
                            onClick={() => void change(async () => onMoveScene(scene.id, "down"))}
                          >
                            Move down
                          </Button>
                        </>
                      ) : null}
                      {onAddScene ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={busy}
                          onClick={() => {
                            setAdding(adding === scene.id ? null : scene.id);
                            setConfirming(null);
                          }}
                        >
                          Add a scene after this
                        </Button>
                      ) : null}
                      {onDeleteScene && story.scenes.length > 1 ? (
                        confirming === scene.id ? (
                          <span className="flex items-center gap-2 text-sm">
                            Delete this scene?
                            <Button size="sm" disabled={busy} onClick={() => void confirmDelete(scene.id)}>
                              Yes, delete
                            </Button>
                            <Button variant="ghost" size="sm" disabled={busy} onClick={() => setConfirming(null)}>
                              Keep it
                            </Button>
                          </span>
                        ) : (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={busy}
                            onClick={() => {
                              setConfirming(scene.id);
                              setAdding(null);
                            }}
                          >
                            Delete scene
                          </Button>
                        )
                      ) : null}
                    </div>
                    {adding === scene.id ? (
                      <div className="space-y-4 border-t border-neutral-200 pt-4">
                        <p className="text-sm text-neutral-600">
                          The new scene starts in the same place, with the same people, as this one. Write its narration in
                          your own words: the program writes none. You can change everything else afterwards.
                        </p>
                        <Field label="Narration" htmlFor={`new-narration-${scene.id}`}>
                          <Textarea
                            id={`new-narration-${scene.id}`}
                            className="min-h-32"
                            value={draft.narration}
                            onChange={(event) => setDraft({ ...draft, narration: event.target.value })}
                          />
                        </Field>
                        <Field label="Title (optional)" htmlFor={`new-title-${scene.id}`}>
                          <Input
                            id={`new-title-${scene.id}`}
                            maxLength={120}
                            value={draft.title}
                            onChange={(event) => setDraft({ ...draft, title: event.target.value })}
                          />
                        </Field>
                        <div className="flex flex-wrap gap-3">
                          <Button size="sm" disabled={busy || draft.narration.trim() === ""} onClick={() => void submitNewScene(scene.id)}>
                            {busy ? "Adding" : "Add scene"}
                          </Button>
                          <Button variant="ghost" size="sm" disabled={busy} onClick={() => setAdding(null)}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    ) : null}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </section>

      <details>
        <summary className="cursor-pointer text-sm font-medium transition-colors hover:text-neutral-600">
          Story JSON
        </summary>
        <pre className="mt-4 max-h-96 overflow-auto bg-neutral-50 p-4 text-xs leading-relaxed">
          {JSON.stringify(story, null, 2)}
        </pre>
      </details>
    </div>
  );
}
