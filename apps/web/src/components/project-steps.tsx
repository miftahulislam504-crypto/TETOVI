import { cn } from "@/lib/cn";
import { nextStep, type Step, type StepState } from "@/lib/steps";

const DOT: Record<StepState, string> = {
  done: "bg-black",
  ready: "border-2 border-black bg-white",
  attention: "border-2 border-black bg-white ring-2 ring-black ring-offset-1",
  working: "animate-pulse border-2 border-black bg-neutral-300",
  todo: "border-2 border-black bg-white",
  locked: "border-2 border-neutral-300 bg-white",
};

const WORD: Record<StepState, string> = {
  done: "done",
  ready: "ready",
  attention: "needs you",
  working: "working",
  todo: "next",
  locked: "locked",
};

/**
 * The five stages with a dot for where each stands, and one line below for what to do next (or why a step is locked).
 * A locked step is not a link. The list scrolls sideways on a narrow screen instead of squeezing the labels.
 */
export function ProjectSteps({ steps }: { steps: Step[] }) {
  const next = nextStep(steps);
  const lockedReason = steps.find((step) => step.state === "locked" && step.reason)?.reason;
  const line = next && next.reason ? `${next.label}: ${next.reason}` : (lockedReason ?? "");
  return (
    <nav aria-label="Project steps" className="space-y-2">
      <ol className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1">
        {steps.map((step, index) => {
          const body = (
            <>
              <span aria-hidden className={cn("h-3 w-3 shrink-0 rounded-full", DOT[step.state])} />
              <span className="font-medium">
                {index + 1}. {step.label}
              </span>
              <span className="text-xs text-neutral-500">{WORD[step.state]}</span>
            </>
          );
          const base = "flex min-h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-full border px-4 text-sm";
          return (
            <li key={step.key}>
              {step.state === "locked" ? (
                <span
                  aria-disabled="true"
                  title={step.reason}
                  className={cn(base, "border-neutral-200 text-neutral-400")}
                >
                  {body}
                </span>
              ) : (
                <a
                  href={`#${step.anchor}`}
                  aria-current={next?.key === step.key ? "step" : undefined}
                  className={cn(base, "border-neutral-300 hover:border-black", next?.key === step.key && "border-black")}
                >
                  {body}
                </a>
              )}
            </li>
          );
        })}
      </ol>
      {line ? (
        <p role="status" className="text-sm text-neutral-600">
          {line}
        </p>
      ) : null}
    </nav>
  );
}
