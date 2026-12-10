"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/fields";
import { humanize } from "@/lib/format";
import {
  CAMERA_MOVES,
  EMOTIONS,
  TIMES_OF_DAY,
  TRANSITIONS,
  type Character,
  type DialogueLine,
  type Emotion,
  type Scene,
} from "@/types/story";

interface Props {
  scene: Scene;
  /** The places the story engine knows (from /api/vocabulary). With them, a scene made by engine v2 can be given a place. */
  places?: { id: string; label: string; art?: "exact" | "close" | "none" }[];
  characters: Character[];
  onSave: (scene: Scene) => Promise<void>;
  onCancel: () => void;
}

function Options({ values }: { values: readonly string[] }) {
  return (
    <>
      {values.map((value) => (
        <option key={value} value={value}>
          {humanize(value)}
        </option>
      ))}
    </>
  );
}

export function SceneEditor({ scene, places, characters, onSave, onCancel }: Props) {
  const [draft, setDraft] = useState<Scene>(scene);
  const [duration, setDuration] = useState(String(scene.estimated_duration_seconds));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const field = (name: string) => `${scene.id}-${name}`;

  function set<K extends keyof Scene>(key: K, value: Scene[K]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  // Choosing the place the picture will show. The English location text follows it, and the choice is the person's.
  function setPlace(id: string) {
    const label = places?.find((p) => p.id === id)?.label ?? draft.location;
    setDraft((current) =>
      current.direction
        ? {
            ...current,
            location: id === "unknown" ? current.location : label,
            direction: {
              ...current.direction,
              location: id,
              sources: { ...current.direction.sources, location: "hint" },
              flags: current.direction.flags.filter((f) => !f.startsWith("review:place_unknown")),
            },
          }
        : current,
    );
  }

  // A speaker is always visible in the scene, so keep characters_present in step.
  function withSpeakerPresent(current: Scene, characterId: string): Scene {
    return current.characters_present.includes(characterId)
      ? current
      : { ...current, characters_present: [...current.characters_present, characterId] };
  }

  function setLine(index: number, change: Partial<DialogueLine>) {
    setDraft((current) => {
      const dialogue = current.dialogue.map((line, i) => (i === index ? { ...line, ...change } : line));
      const next = { ...current, dialogue };
      return change.character_id ? withSpeakerPresent(next, change.character_id) : next;
    });
  }

  function addLine() {
    if (characters.length === 0) return;
    const line: DialogueLine = { character_id: characters[0].id, text: "", emotion: "neutral" };
    setDraft((current) => withSpeakerPresent({ ...current, dialogue: [...current.dialogue, line] }, line.character_id));
  }

  function removeLine(index: number) {
    set("dialogue", draft.dialogue.filter((_, i) => i !== index));
  }

  function togglePresent(characterId: string) {
    const present = draft.characters_present.includes(characterId)
      ? draft.characters_present.filter((id) => id !== characterId)
      : [...draft.characters_present, characterId];
    set("characters_present", present);
  }

  async function save() {
    setError(null);
    const seconds = Number(duration);
    if (!draft.title.trim() || !draft.location.trim() || !draft.mood.trim() || !draft.visual_description.trim()) {
      return setError("Title, location, mood and visual description cannot be empty.");
    }
    if (!Number.isFinite(seconds) || seconds <= 0 || seconds > 120) {
      return setError("Length must be a number of seconds between 1 and 120.");
    }
    if (!draft.narration.trim() && draft.dialogue.length === 0) {
      return setError("A scene needs narration, dialogue, or both.");
    }
    if (draft.dialogue.some((line) => !line.text.trim())) {
      return setError("Every dialogue line needs text. Remove the empty ones.");
    }
    setSaving(true);
    try {
      await onSave({ ...draft, estimated_duration_seconds: seconds });
    } catch (err) {
      setError(err instanceof Error ? err.message : "The scene could not be saved.");
      setSaving(false);
    }
  }

  return (
    <div className="min-w-0 flex-1 space-y-6">
      <Field label="Title" htmlFor={field("title")}>
        <Input id={field("title")} value={draft.title} onChange={(e) => set("title", e.target.value)} />
      </Field>

      {draft.direction && places ? (
        <Field label="Place for the picture" htmlFor={field("place")}>
          <Select id={field("place")} value={draft.direction.location} onChange={(e) => setPlace(e.target.value)}>
            {draft.direction.location === "unknown" ? <option value="unknown">Not chosen yet</option> : null}
            {places.map((place) => (
              <option key={place.id} value={place.id}>
                {humanize(place.label)}
                {place.art === "none" ? " (no picture yet)" : place.art === "close" ? " (close picture)" : ""}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}

      <div className="grid gap-6 sm:grid-cols-2">
        <Field label="Location" htmlFor={field("location")}>
          <Input id={field("location")} value={draft.location} onChange={(e) => set("location", e.target.value)} />
        </Field>
        <Field label="Mood" htmlFor={field("mood")}>
          <Input id={field("mood")} value={draft.mood} onChange={(e) => set("mood", e.target.value)} />
        </Field>
      </div>

      <div className="grid gap-6 sm:grid-cols-2">
        <Field label="Emotion" htmlFor={field("emotion")}>
          <Select id={field("emotion")} value={draft.emotion} onChange={(e) => set("emotion", e.target.value as Emotion)}>
            <Options values={EMOTIONS} />
          </Select>
        </Field>
        <Field label="Time of day" htmlFor={field("time")}>
          <Select id={field("time")} value={draft.time_of_day} onChange={(e) => set("time_of_day", e.target.value as Scene["time_of_day"])}>
            <Options values={TIMES_OF_DAY} />
          </Select>
        </Field>
      </div>

      <Field label="Narration" htmlFor={field("narration")}>
        <Textarea
          id={field("narration")}
          className="min-h-28"
          value={draft.narration}
          onChange={(e) => set("narration", e.target.value)}
        />
      </Field>

      <fieldset className="space-y-3">
        <legend className="text-sm font-medium">Dialogue</legend>
        {draft.dialogue.map((line, index) => (
          <div key={index} className="grid gap-3 border border-neutral-200 p-4 sm:grid-cols-2">
            <Select
              aria-label="Speaker"
              value={line.character_id}
              onChange={(e) => setLine(index, { character_id: e.target.value })}
            >
              {characters.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Emotion of this line"
              value={line.emotion}
              onChange={(e) => setLine(index, { emotion: e.target.value as Emotion })}
            >
              <Options values={EMOTIONS} />
            </Select>
            <Input
              aria-label="Line"
              className="font-serif sm:col-span-2"
              value={line.text}
              onChange={(e) => setLine(index, { text: e.target.value })}
            />
            <Button variant="ghost" size="sm" className="justify-self-start px-0" onClick={() => removeLine(index)}>
              Remove line
            </Button>
          </div>
        ))}
        <Button variant="secondary" size="sm" onClick={addLine} disabled={characters.length === 0}>
          Add line
        </Button>
      </fieldset>

      {characters.length > 0 ? (
        <fieldset className="space-y-3">
          <legend className="text-sm font-medium">Characters in this scene</legend>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {characters.map((c) => (
              <label key={c.id} className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-black"
                  checked={draft.characters_present.includes(c.id)}
                  onChange={() => togglePresent(c.id)}
                />
                {c.name}
              </label>
            ))}
          </div>
        </fieldset>
      ) : null}

      <Field label="Visual description" htmlFor={field("visual")} hint="Describe the picture in English. Do not redescribe characters; their look comes from the character bible.">
        <Textarea
          id={field("visual")}
          className="min-h-24 font-sans"
          value={draft.visual_description}
          onChange={(e) => set("visual_description", e.target.value)}
        />
      </Field>

      <div className="grid gap-6 sm:grid-cols-3">
        <Field label="Camera" htmlFor={field("camera")}>
          <Select id={field("camera")} value={draft.camera} onChange={(e) => set("camera", e.target.value as Scene["camera"])}>
            <Options values={CAMERA_MOVES} />
          </Select>
        </Field>
        <Field label="Transition" htmlFor={field("transition")}>
          <Select id={field("transition")} value={draft.transition} onChange={(e) => set("transition", e.target.value as Scene["transition"])}>
            <Options values={TRANSITIONS} />
          </Select>
        </Field>
        <Field label="Length" htmlFor={field("duration")} hint="Seconds.">
          <Input id={field("duration")} inputMode="decimal" value={duration} onChange={(e) => setDuration(e.target.value)} />
        </Field>
      </div>

      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}

      <div className="flex gap-3">
        <Button onClick={save} disabled={saving}>
          {saving ? "Saving" : "Save scene"}
        </Button>
        <Button variant="ghost" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
