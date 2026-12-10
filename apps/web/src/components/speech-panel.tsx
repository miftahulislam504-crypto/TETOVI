"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/fields";
import { api } from "@/lib/api";
import type { EnglishWords, PronunciationEntries } from "@/types/voice";

const POLICY_LABEL: Record<EnglishWords, string> = {
  phonetic: "Through the pronunciation dictionary (recommended)",
  as_is: "Give the voice the English word as written",
};

const POLICY_HINT: Record<EnglishWords, string> = {
  phonetic:
    "English words in Bengali text are replaced by the spelling you set below. A word that is not in the dictionary is " +
    "left as it is and flagged on its line, so you can add it.",
  as_is: "The voice gets English words untouched and says them its own way. Numbers are still turned into words.",
};

interface Row {
  id: number;
  word: string;
  spoken: string;
}

interface Props {
  projectId: string;
  policy: EnglishWords;
  disabled: boolean;
  onPolicyChange: (policy: EnglishWords) => void;
  /** Called after the dictionary was saved, so the lines it changes show as outdated. */
  onDictionarySaved: () => void;
}

export function SpeechPanel({ projectId, policy, disabled, onPolicyChange, onDictionarySaved }: Props) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [saved, setSaved] = useState<PronunciationEntries>({});
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [nextId, setNextId] = useState(1);

  useEffect(() => {
    let active = true;
    api
      .getPronunciation()
      .then(({ entries }) => {
        if (!active) return;
        const list = Object.entries(entries).map(([word, spoken], index) => ({ id: index + 1, word, spoken }));
        setRows(list);
        setSaved(entries);
        setNextId(list.length + 1);
      })
      .catch((err: Error) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, [projectId]);

  const current: PronunciationEntries = {};
  for (const row of rows ?? []) {
    if (row.word.trim() || row.spoken.trim()) current[row.word.trim()] = row.spoken.trim();
  }
  const dirty = JSON.stringify(current) !== JSON.stringify(saved);

  function update(id: number, patch: Partial<Row>) {
    setRows((list) => (list ?? []).map((row) => (row.id === id ? { ...row, ...patch } : row)));
  }

  async function save() {
    setError(null);
    setSaving(true);
    try {
      const result = await api.savePronunciation(current);
      setSaved(result.entries);
      onDictionarySaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The dictionary could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <Field label="English words in Bengali text" htmlFor="english-words" hint={POLICY_HINT[policy]}>
        <Select
          id="english-words"
          value={policy}
          disabled={disabled}
          onChange={(event) => onPolicyChange(event.target.value as EnglishWords)}
        >
          {(Object.keys(POLICY_LABEL) as EnglishWords[]).map((key) => (
            <option key={key} value={key}>
              {POLICY_LABEL[key]}
            </option>
          ))}
        </Select>
      </Field>

      <details className="rounded-lg border border-neutral-200 px-4 py-3">
        <summary className="cursor-pointer text-sm font-medium">
          Pronunciation dictionary{rows ? `, ${Object.keys(saved).length} words` : ""}
        </summary>
        <div className="space-y-4 pt-4">
          <p className="text-sm text-neutral-600">
            Write a word or phrase on the left and how a Bengali voice should say it on the right. Subtitles and the
            storyboard keep the original spelling.
          </p>
          {rows === null && !error ? <p className="text-sm text-neutral-500">Loading...</p> : null}
          <ul className="space-y-4">
            {(rows ?? []).map((row) => (
              <li key={row.id} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-center">
                <Input
                  aria-label="Word or phrase"
                  placeholder="My Life, My Rules"
                  value={row.word}
                  disabled={saving}
                  onChange={(event) => update(row.id, { word: event.target.value })}
                />
                <Input
                  aria-label="How it is said"
                  placeholder="মাই লাইফ, মাই রুলস"
                  lang="bn"
                  value={row.spoken}
                  disabled={saving}
                  onChange={(event) => update(row.id, { spoken: event.target.value })}
                />
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={saving}
                  onClick={() => setRows((list) => (list ?? []).filter((item) => item.id !== row.id))}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-3">
            <Button
              size="sm"
              variant="secondary"
              disabled={saving || rows === null}
              onClick={() => {
                setRows((list) => [...(list ?? []), { id: nextId, word: "", spoken: "" }]);
                setNextId(nextId + 1);
              }}
            >
              Add a word
            </Button>
            <Button size="sm" onClick={() => void save()} disabled={saving || !dirty || rows === null}>
              {saving ? "Saving..." : "Save dictionary"}
            </Button>
          </div>
          {error ? (
            <p role="alert" className="border border-black px-4 py-3 text-sm">
              {error}
            </p>
          ) : null}
        </div>
      </details>
    </div>
  );
}
