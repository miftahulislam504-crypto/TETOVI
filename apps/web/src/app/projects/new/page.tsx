import { ProjectForm } from "@/components/project-form";

export default function NewProjectPage() {
  return (
    <div className="space-y-10">
      <h1 className="text-4xl font-semibold tracking-tight">New project</h1>
      <ProjectForm />
    </div>
  );
}
