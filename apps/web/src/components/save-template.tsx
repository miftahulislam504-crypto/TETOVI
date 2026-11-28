"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/fields";
import { api } from "@/lib/api";

/** Saves the setup of a project (not its story) so new projects can start from it. */
export function SaveTemplate({ projectId }: { projectId: string }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedAs, setSavedAs] = useState<string | null>(null);

  async function save() {
    setError(null);
    setSavedAs(null);
    if (!name.trim()) {
      setError("Enter a name for the template.");
      return;
    }
    setSaving(true);
    try {
      const template = await api.saveTemplate({ project_id: projectId, name: name.trim(), description: description.trim() });
      setSavedAs(template.name);
      setName("");
      setDescription("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The template could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="max-w-xl space-y-6">
      <p className="text-sm text-neutral-600">
        A template keeps the shape of this video, its target length, the narrator voice, the render settings and the
        emotion model. It does not keep the story, its characters or its cast. Choose it when you create a new project.
      </p>
      <Field label="Template name" htmlFor="template-name">
        <Input id="template-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} />
      </Field>
      <Field label="Description" htmlFor="template-description" hint="Optional.">
        <Input
          id="template-description"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          maxLength={300}
        />
      </Field>
      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}
      {savedAs ? (
        <p role="status" className="text-sm">
          Saved as the template "{savedAs}".
        </p>
      ) : null}
      <Button variant="secondary" onClick={() => void save()} disabled={saving}>
        {saving ? "Saving" : "Save as template"}
      </Button>
    </div>
  );
}
