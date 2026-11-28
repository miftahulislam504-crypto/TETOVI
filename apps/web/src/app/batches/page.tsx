import { BatchNew } from "@/components/batch-new";

export default function BatchesPage() {
  return (
    <div className="space-y-10">
      <div className="space-y-2">
        <h1 className="text-4xl font-semibold tracking-tight">Batch rendering</h1>
        <p className="text-neutral-600">Render several finished projects in one go.</p>
      </div>
      <BatchNew />
    </div>
  );
}
