"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/fields";
import { api, files } from "@/lib/api";
import type { VoiceInfo, VoiceTest } from "@/types/voice";

const SCORES = [1, 2, 3, 4, 5];

interface Props {
  /** The voices of the project's language. */
  voices: VoiceInfo[];
  /** The narrator's voice, which is tested first. */
  preferredId: string | null;
  disabled: boolean;
  /** Called after a rating was saved or cleared, because the voice list shows who is verified. */
  onRated: () => void;
}

/** Hear three lines in a voice, give it 1 to 5. A rating of 4 or more makes the voice verified. */
export function VoiceTestPanel({ voices, preferredId, disabled, onRated }: Props) {
  const testable = voices.filter((voice) => voice.available);
  const [voiceId, setVoiceId] = useState<string>("");
  const [test, setTest] = useState<VoiceTest | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsCredits, setNeedsCredits] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  // Start with the narrator's voice when it can be tested, else the first voice that can run.
  useEffect(() => {
    if (voiceId && testable.some((v) => v.id === voiceId)) return;
    const first = testable.find((v) => v.id === preferredId) ?? testable.find((v) => v.engine !== "placeholder") ?? testable[0];
    setVoiceId(first?.id ?? "");
  }, [testable, preferredId, voiceId]);

  const load = useCallback(async (id: string) => {
    setError(null);
    setNeedsCredits(null);
    try {
      const loaded = await api.getVoiceTest(id);
      setTest(loaded);
      setNote(loaded.note);
    } catch (err) {
      setTest(null);
      setError(err instanceof Error ? err.message : "The test could not be loaded.");
    }
  }, []);

  useEffect(() => {
    if (voiceId) void load(voiceId);
  }, [voiceId, load]);

  async function make(allowCredits: boolean) {
    setBusy(true);
    setError(null);
    try {
      setTest(await api.makeVoiceTest(voiceId, allowCredits));
      setNeedsCredits(null);
      setVersion((v) => v + 1);
    } catch (err) {
      const message = err instanceof Error ? err.message : "The test lines could not be made.";
      if (message.startsWith("This voice is metered")) setNeedsCredits(message);
      else setError(message);
    } finally {
      setBusy(false);
    }
  }

  async function rate(score: number) {
    setBusy(true);
    setError(null);
    try {
      setTest(await api.rateVoice(voiceId, score, note));
      onRated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The rating could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  async function clear() {
    setBusy(true);
    setError(null);
    try {
      setTest(await api.clearVoiceRating(voiceId));
      setNote("");
      onRated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The rating could not be removed.");
    } finally {
      setBusy(false);
    }
  }

  if (testable.length === 0) return null;
  const allReady = test?.lines.every((line) => line.ready) ?? false;
  const locked = disabled || busy;

  return (
    <section className="space-y-4" aria-labelledby="voice-test-heading">
      <div className="space-y-1">
        <h3 id="voice-test-heading" className="text-lg font-semibold">
          Test a voice
        </h3>
        <p className="max-w-prose text-sm text-neutral-600">
          Play three short lines in a voice, then give it 1 to 5. A voice you rate {test?.verified_score ?? 4} or more is
          marked verified. A voice is only verified by your listening, never by this page.
        </p>
      </div>

      <div className="max-w-md">
        <Field label="Voice" htmlFor="voice-test-select">
          <Select
            id="voice-test-select"
            value={voiceId}
            disabled={locked}
            onChange={(event) => setVoiceId(event.target.value)}
          >
            {testable.map((voice) => (
              <option key={voice.id} value={voice.id}>
                {voice.label}
                {voice.verified ? " (verified)" : ""}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      {test ? (
        <div className="space-y-4">
          {test.rating_outdated ? (
            <p className="text-sm font-medium">
              This voice changed after you rated it, so the old rating no longer counts. Listen again.
            </p>
          ) : null}

          <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
            {test.lines.map((line) => (
              <li key={line.number} className="space-y-2 py-3">
                <p lang="und" className="text-base">
                  {line.text}
                </p>
                {line.ready ? (
                  <audio
                    controls
                    preload="none"
                    className="w-full max-w-md"
                    src={files.voiceTest(test.voice_id, line.number, `${version}-${test.rating ?? 0}`)}
                  />
                ) : (
                  <p className="text-sm text-neutral-500">Not made yet.</p>
                )}
              </li>
            ))}
          </ul>

          <div className="flex flex-wrap gap-3">
            <Button variant="secondary" size="sm" disabled={locked} onClick={() => void make(false)}>
              {busy ? "Working" : allReady ? "Make the lines again" : "Make the three lines"}
            </Button>
          </div>

          {needsCredits ? (
            <div role="alert" className="space-y-3 border border-black px-4 py-3 text-sm">
              <p>{needsCredits}</p>
              <Button size="sm" disabled={locked} onClick={() => void make(true)}>
                Spend the credits and make them
              </Button>
            </div>
          ) : null}

          {!test.can_verify ? (
            <p className="text-sm font-medium">This voice plays tones, not speech, so it cannot be verified.</p>
          ) : allReady ? (
            <div className="space-y-3">
              <p className="text-sm font-medium" id="voice-rating-label">
                How did it sound?{" "}
                {test.rating !== null
                  ? `Your rating: ${test.rating}${test.verified ? ", verified" : ", not verified"}.`
                  : "1 is poor, 5 is natural."}
              </p>
              <div role="group" aria-labelledby="voice-rating-label" className="flex flex-wrap gap-2">
                {SCORES.map((score) => (
                  <Button
                    key={score}
                    size="sm"
                    variant={test.rating === score ? "primary" : "secondary"}
                    aria-pressed={test.rating === score}
                    disabled={locked}
                    onClick={() => void rate(score)}
                  >
                    {score}
                  </Button>
                ))}
              </div>
              <div className="max-w-md">
                <Field label="Note (optional)" htmlFor="voice-test-note" hint="For example, which words it mispronounced.">
                  <Input id="voice-test-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
                </Field>
              </div>
              {test.rating !== null ? (
                <Button variant="ghost" size="sm" disabled={locked} onClick={() => void clear()}>
                  Remove my rating
                </Button>
              ) : null}
            </div>
          ) : (
            <p className="text-sm text-neutral-500">Make the lines and play them before rating.</p>
          )}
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
