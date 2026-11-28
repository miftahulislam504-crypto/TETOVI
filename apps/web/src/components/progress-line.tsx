/** Thin indeterminate bar that shows work is in progress. */
export function ProgressLine({ label }: { label: string }) {
  return (
    <div role="status" aria-live="polite" className="space-y-3">
      <div className="relative h-px w-full overflow-hidden bg-neutral-200">
        <div className="absolute inset-y-0 left-0 w-2/5 animate-sweep bg-black" />
      </div>
      <p className="text-sm text-neutral-600">{label}</p>
    </div>
  );
}
