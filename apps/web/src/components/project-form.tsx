"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Button, buttonClasses } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/fields";
import { api } from "@/lib/api";
import type { AspectRatio, Language } from "@/types/story";
import type { ProjectTemplate } from "@/types/template";

const SUBTITLES: Record<string, string> = { off: "no subtitles", burned: "subtitles in the picture", soft: "subtitles as a track", both: "subtitles in the picture and as a track" };

/** One line about what a template sets, besides its shape. */
function describeTemplate(template: ProjectTemplate): string {
  const settings = template.render_settings;
  const parts = [
    SUBTITLES[settings.subtitles] ?? settings.subtitles,
    settings.music === "off" ? "no music" : settings.music === "file" ? "music from a file" : "generated music",
    settings.ambience ? "ambient sound" : "no ambient sound",
    `${template.emotion_model} emotion`,
  ];
  return parts.join(", ");
}

export function ProjectForm() {
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [storyText, setStoryText] = useState("");
  const [language, setLanguage] = useState<Language>("bn");
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("16:9");
  const [duration, setDuration] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [templates, setTemplates] = useState<ProjectTemplate[]>([]);
  const [templateId, setTemplateId] = useState("");
  const [created, setCreated] = useState<{ id: string; notes: string[] } | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listTemplates()
      .then((data) => active && setTemplates(data))
      .catch(() => undefined); // Templates are optional: the form works without them.
    return () => {
      active = false;
    };
  }, []);

  const template = templates.find((item) => item.id === templateId) ?? null;

  function chooseTemplate(id: string) {
    setTemplateId(id);
    const chosen = templates.find((item) => item.id === id);
    if (!chosen) return;
    setAspectRatio(chosen.aspect_ratio);
    setDuration(chosen.target_duration_seconds === null ? "" : String(chosen.target_duration_seconds));
    if (chosen.language) setLanguage(chosen.language);
  }

  async function deleteTemplate() {
    if (!template || template.builtin) return;
    if (!window.confirm(`Delete the template "${template.name}"? Projects made from it are not affected.`)) return;
    try {
      await api.deleteTemplate(template.id);
      setTemplates((current) => current.filter((item) => item.id !== template.id));
      setTemplateId("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The template could not be deleted.");
    }
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!title.trim()) return setError("Enter a title for the project.");
    if (!storyText.trim()) return setError("Enter the story text.");

    const seconds = duration.trim() === "" ? null : Number(duration);
    if (seconds !== null && (!Number.isInteger(seconds) || seconds < 5 || seconds > 3600)) {
      return setError("Target duration must be a whole number of seconds between 5 and 3600.");
    }

    setSubmitting(true);
    try {
      if (template) {
        const result = await api.useTemplate(template.id, { title, story_text: storyText, language });
        if (result.notes.length > 0) {
          setCreated({ id: result.project.id, notes: result.notes });
          setSubmitting(false);
          return;
        }
        router.push(`/projects/${result.project.id}`);
        return;
      }
      const project = await api.createProject({
        title,
        story_text: storyText,
        language,
        aspect_ratio: aspectRatio,
        target_duration_seconds: seconds,
      });
      router.push(`/projects/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The project could not be created.");
      setSubmitting(false);
    }
  }

  if (created) {
    return (
      <div role="status" className="space-y-5 border border-black p-6">
        <p className="text-lg font-medium">The project was created.</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-neutral-700">
          {created.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
        <Link href={`/projects/${created.id}`} className={buttonClasses("primary")}>
          Open project
        </Link>
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} className="space-y-8" noValidate>
      {templates.length > 0 ? (
        <div className="max-w-xl space-y-3">
          <Field
            label="Start from a template"
            htmlFor="template"
            hint={template ? template.description || "A saved setup." : "Optional. A template sets the shape of the video, the render settings and the emotion model."}
          >
            <Select id="template" value={templateId} onChange={(e) => chooseTemplate(e.target.value)}>
              <option value="">No template</option>
              {templates.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                  {item.builtin ? "" : " (saved)"}
                </option>
              ))}
            </Select>
          </Field>
          {template ? (
            <div className="space-y-2 text-sm text-neutral-600">
              <p>{describeTemplate(template)}.</p>
              {!template.builtin ? (
                <Button variant="ghost" size="sm" onClick={() => void deleteTemplate()}>
                  Delete this template
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      <Field label="Title" htmlFor="title">
        <Input id="title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
      </Field>

      <Field label="Story" htmlFor="story" hint="Paste or write the story. Bengali and English are supported.">
        <Textarea id="story" value={storyText} onChange={(e) => setStoryText(e.target.value)} rows={14} />
      </Field>

      <div className="grid gap-8 sm:grid-cols-3">
        <Field label="Story language" htmlFor="language">
          <Select id="language" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
            <option value="bn">Bengali</option>
            <option value="en">English</option>
          </Select>
        </Field>
        <Field label="Aspect ratio" htmlFor="aspect">
          <Select
            id="aspect"
            value={aspectRatio}
            disabled={template !== null}
            onChange={(e) => setAspectRatio(e.target.value as AspectRatio)}
          >
            <option value="16:9">16:9 landscape</option>
            <option value="9:16">9:16 vertical</option>
            <option value="1:1">1:1 square</option>
          </Select>
        </Field>
        <Field label="Target duration" htmlFor="duration" hint={template ? "Set by the template." : "Seconds. Optional."}>
          <Input
            id="duration"
            inputMode="numeric"
            disabled={template !== null}
            value={duration}
            onChange={(e) => setDuration(e.target.value)}
            placeholder="60"
          />
        </Field>
      </div>

      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}

      <div className="flex items-center gap-4">
        <Button type="submit" disabled={submitting}>
          {submitting ? "Creating project" : "Create project"}
        </Button>
        <Link href="/" className={buttonClasses("ghost")}>
          Cancel
        </Link>
      </div>
    </form>
  );
}
