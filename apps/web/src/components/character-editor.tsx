"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/fields";
import type { AgeGroup, Character, Gender } from "@/types/story";

const GENDERS: { value: Gender; label: string }[] = [
  { value: "unknown", label: "Not said" },
  { value: "female", label: "Female" },
  { value: "male", label: "Male" },
];

const AGE_GROUPS: { value: AgeGroup; label: string }[] = [
  { value: "unknown", label: "Not said" },
  { value: "child", label: "Child" },
  { value: "teen", label: "Teenager" },
  { value: "adult", label: "Adult" },
  { value: "elder", label: "Elder" },
];

interface Props {
  character: Character;
  onSave: (character: Character) => Promise<void>;
  onCancel: () => void;
}

export function CharacterEditor({ character, onSave, onCancel }: Props) {
  const [draft, setDraft] = useState<Character>(character);
  const [colors, setColors] = useState(character.colors.join(", "));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const field = (name: string) => `${character.id}-${name}`;

  function set<K extends keyof Character>(key: K, value: Character[K]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  async function save() {
    setError(null);
    if (!draft.name.trim() || !draft.role.trim() || !draft.appearance.trim()) {
      return setError("Name, role and appearance cannot be empty.");
    }
    setSaving(true);
    try {
      await onSave({
        ...draft,
        colors: colors.split(",").map((c) => c.trim()).filter(Boolean),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "The character could not be saved.");
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6 py-2">
      <div className="grid gap-6 sm:grid-cols-3">
        <Field label="Name" htmlFor={field("name")}>
          <Input id={field("name")} value={draft.name} onChange={(e) => set("name", e.target.value)} />
        </Field>
        <Field label="Role" htmlFor={field("role")}>
          <Input id={field("role")} value={draft.role} onChange={(e) => set("role", e.target.value)} />
        </Field>
        <Field label="Age" htmlFor={field("age")}>
          <Input id={field("age")} value={draft.age_description} onChange={(e) => set("age_description", e.target.value)} />
        </Field>
      </div>

      <div className="grid gap-6 sm:grid-cols-2">
        <Field label="Gender" htmlFor={field("gender")} hint="Used to suggest a voice. Leave as Not said if the story does not say.">
          <Select id={field("gender")} value={draft.gender} onChange={(e) => set("gender", e.target.value as Gender)}>
            {GENDERS.map((g) => (
              <option key={g.value} value={g.value}>
                {g.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Age group" htmlFor={field("age-group")} hint="Also used to suggest a voice.">
          <Select
            id={field("age-group")}
            value={draft.age_group}
            onChange={(e) => set("age_group", e.target.value as AgeGroup)}
          >
            {AGE_GROUPS.map((a) => (
              <option key={a.value} value={a.value}>
                {a.label}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      <Field label="Appearance" htmlFor={field("appearance")} hint="One sentence summary, in English.">
        <Textarea
          id={field("appearance")}
          className="min-h-20 font-sans"
          value={draft.appearance}
          onChange={(e) => set("appearance", e.target.value)}
        />
      </Field>

      <div className="grid gap-6 sm:grid-cols-2">
        <Field label="Hair" htmlFor={field("hair")}>
          <Input id={field("hair")} value={draft.hair} onChange={(e) => set("hair", e.target.value)} />
        </Field>
        <Field label="Clothing" htmlFor={field("clothing")}>
          <Input id={field("clothing")} value={draft.clothing} onChange={(e) => set("clothing", e.target.value)} />
        </Field>
        <Field label="Colors" htmlFor={field("colors")} hint="Separate with commas.">
          <Input id={field("colors")} value={colors} onChange={(e) => setColors(e.target.value)} />
        </Field>
        <Field label="Distinctive features" htmlFor={field("features")} hint="Write none if there is nothing.">
          <Input
            id={field("features")}
            value={draft.distinctive_features}
            onChange={(e) => set("distinctive_features", e.target.value)}
          />
        </Field>
      </div>

      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}

      <div className="flex gap-3">
        <Button onClick={save} disabled={saving}>
          {saving ? "Saving" : "Save character"}
        </Button>
        <Button variant="ghost" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
