"use client";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import { humanize } from "@/lib/format";
import type { Coverage, CoverageItem, CoverageStatus, SceneCoverage } from "@/types/visual";

// Colour is never the only cue: every chip also says what it is in words.
const WORDS: Record<CoverageStatus, string> = { ok: "Sure", review: "Check", unresolved: "Missing" };
const DOT: Record<CoverageStatus, string> = { ok: "bg-green-600", review: "bg-amber-500", unresolved: "bg-red-600" };
const KIND: Record<CoverageItem["kind"], string> = {
  location: "Place",
  prop: "Prop",
  pose: "Pose",
  expression: "Face",
  metaphor: "Symbol",
};

export function StatusDot({ status }: { status: CoverageStatus }) {
  return <span aria-hidden="true" className={cn("inline-block h-2.5 w-2.5 rounded-full", DOT[status])} />;
}

function Chip({ item, person }: { item: CoverageItem; person: string | null }) {
  const name = item.kind === "location" || item.kind === "metaphor" || item.kind === "prop" ? item.label : humanize(item.wanted === "unknown" ? item.id ?? "unknown" : item.wanted);
  return (
    <li className="flex items-start gap-2 border border-neutral-300 px-3 py-2 text-sm">
      <span className="mt-1.5 shrink-0">
        <StatusDot status={item.status} />
      </span>
      <span className="min-w-0">
        <span className="font-medium">
          {KIND[item.kind]}
          {person ? ` (${person})` : ""}: {name}
        </span>{" "}
        <span className="text-neutral-600">
          {WORDS[item.status]}, {Math.round(item.confidence * 100)}%
        </span>
        {item.reason ? <span className="block text-neutral-600">{item.reason}</span> : null}
      </span>
    </li>
  );
}

/** The report of one scene: every picture decision as a chip, and a one-tap choice when a place is missing. */
export function SceneCoveragePanel({
  coverage,
  names,
  busy,
  onChoosePlace,
}: {
  coverage: SceneCoverage;
  names: Record<string, string>;
  busy: boolean;
  onChoosePlace: (backgroundId: string) => void;
}) {
  // Sure items stay out of the way: what needs a look comes first, the rest is one line.
  const notSure = coverage.items.filter((item) => item.status !== "ok");
  const sure = coverage.items.length - notSure.length;
  const place = coverage.items.find((item) => item.kind === "location");
  const choices = place && place.status === "unresolved" ? place.alternatives : [];
  return (
    <section aria-label="Picture check" className="space-y-3">
      <p className="flex items-center gap-2 text-sm">
        <StatusDot status={coverage.status} />
        <span className="font-medium">
          {coverage.status === "ok" ? "Every picture is sure" : coverage.status === "review" ? "Some pictures need a look" : "A picture is missing"}
        </span>
        <span className="text-neutral-500">
          {coverage.v2 ? `${sure} of ${coverage.items.length} sure` : "No director tags: these are keyword guesses"}
        </span>
      </p>
      {notSure.length > 0 ? (
        <ul className="grid gap-2">
          {notSure.map((item, index) => (
            <Chip key={`${item.kind}-${item.wanted}-${item.character_id ?? ""}-${index}`} item={item} person={item.character_id ? names[item.character_id] ?? item.character_id : null} />
          ))}
        </ul>
      ) : null}
      {choices.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-neutral-600">Use a picture we have:</span>
          {choices.map((choice) => (
            <Button key={choice.id} size="sm" variant="secondary" disabled={busy} onClick={() => onChoosePlace(choice.id)}>
              {choice.label}
            </Button>
          ))}
        </div>
      ) : null}
    </section>
  );
}

/** The whole project in one line, and how much of the vocabulary has a picture. */
export function CoverageSummary({ coverage }: { coverage: Coverage }) {
  const kit = coverage.kit;
  const line = (label: string, count: Coverage["kit"]["locations"]) =>
    `${label} ${count.exact + count.close}/${count.total}`;
  return (
    <section aria-label="Picture coverage" className="space-y-1 border border-neutral-300 px-4 py-3 text-sm">
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="font-medium">Picture check</span>
        <span className="flex items-center gap-1.5">
          <StatusDot status="ok" /> {coverage.green} sure
        </span>
        <span className="flex items-center gap-1.5">
          <StatusDot status="review" /> {coverage.yellow} to check
        </span>
        <span className="flex items-center gap-1.5">
          <StatusDot status="unresolved" /> {coverage.red} missing
        </span>
        <span className="text-neutral-500">of {coverage.scenes} scenes</span>
      </p>
      <p className="text-neutral-500">
        Drawn so far: {line("places", kit.locations)}, {line("props", kit.props)}, {line("poses", kit.poses)}, {line("faces", kit.expressions)}, {line("symbols", kit.metaphors)}
      </p>
    </section>
  );
}
