"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/fields";
import { api } from "@/lib/api";
import type { EmotionModel, VoiceCredits } from "@/types/voice";

const MODEL_LABEL: Record<EmotionModel, string> = {
  basic: "Basic",
  contextual: "Contextual",
};

const MODEL_HINT: Record<EmotionModel, string> = {
  basic: "Each line is performed from its own emotion label and nothing else.",
  contextual:
    "Each line is also shaped by its punctuation and by the lines around it: exclamation marks add force, " +
    "a trailing ellipsis fades out, a change of feeling gets a beat of silence, and the last line is held a little longer.",
};

function credits(value: number): string {
  return Math.round(value).toLocaleString();
}

interface Props {
  projectId: string;
  model: EmotionModel;
  disabled: boolean;
  /** Changes whenever the lines or their voices change, so the credit estimate is read again. */
  refreshKey: string;
  onChange: (model: EmotionModel) => void;
}

export function EmotionPanel({ projectId, model, disabled, refreshKey, onChange }: Props) {
  const [info, setInfo] = useState<VoiceCredits | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [usedInput, setUsedInput] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getVoiceCredits(projectId)
      .then((data) => active && setInfo(data))
      .catch((err: Error) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, [projectId, refreshKey]);

  const correct = useCallback(async () => {
    const used = Number(usedInput);
    if (usedInput.trim() === "" || !Number.isFinite(used) || used < 0) {
      setError("Enter the number of credits used, as shown on the voice service's dashboard.");
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await api.setCreditsUsed(used);
      setInfo(await api.getVoiceCredits(projectId));
      setUsedInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The count could not be saved.");
    } finally {
      setSaving(false);
    }
  }, [usedInput, projectId]);

  return (
    <section className="space-y-4" aria-labelledby="emotion-heading">
      <h3 id="emotion-heading" className="text-lg font-semibold">
        Emotion
      </h3>
      <div className="max-w-md">
        <Field label="Emotion model" htmlFor="emotion-model" hint={MODEL_HINT[model]}>
          <Select
            id="emotion-model"
            value={model}
            disabled={disabled}
            onChange={(event) => onChange(event.target.value as EmotionModel)}
          >
            {(Object.keys(MODEL_LABEL) as EmotionModel[]).map((key) => (
              <option key={key} value={key}>
                {MODEL_LABEL[key]}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      {info?.configured && info.used !== null && info.remaining !== null ? (
        <div className="max-w-prose space-y-2 text-sm text-neutral-700">
          <p>
            ElevenLabs credits this period: {credits(info.used)} of {credits(info.limit)} used, {credits(info.remaining)}{" "}
            left.
          </p>
          {info.pending_segments > 0 ? (
            <p>
              Generating the pending narration costs up to {credits(info.pending_credits)} credits for{" "}
              {info.pending_segments} {info.pending_segments === 1 ? "line" : "lines"}. Lines already made, or made
              before with the same wording and emotion, cost nothing.
            </p>
          ) : null}
          {!info.enough ? (
            <p className="font-medium text-black">
              That is more than the credits left. The lines that do not fit will fail. Lines in other voices are still
              generated.
            </p>
          ) : null}
          <details>
            <summary className="cursor-pointer text-neutral-600 hover:text-black">Correct the count</summary>
            <div className="mt-3 flex max-w-sm items-center gap-3">
              <Input
                aria-label="Credits used"
                inputMode="numeric"
                value={usedInput}
                onChange={(event) => setUsedInput(event.target.value)}
                placeholder="Used, as on the dashboard"
              />
              <Button variant="secondary" size="sm" onClick={() => void correct()} disabled={saving}>
                Save
              </Button>
            </div>
          </details>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {error}
        </p>
      ) : null}
    </section>
  );
}
