"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

type State = { ready: boolean; text: string } | null;

/** Filled dot: the local model is ready. Hollow dot: it is not. */
export function LlmStatus() {
  const [state, setState] = useState<State>(null);

  useEffect(() => {
    let active = true;
    api
      .health()
      .then(({ ollama }) => {
        if (!active) return;
        if (!ollama.reachable) setState({ ready: false, text: "Model offline" });
        else if (!ollama.model_available) setState({ ready: false, text: "Model not installed" });
        else setState({ ready: true, text: `${ollama.model} ready` });
      })
      .catch(() => active && setState({ ready: false, text: "API offline" }));
    return () => {
      active = false;
    };
  }, []);

  if (!state) return null;
  return (
    <p className="hidden items-center gap-2 text-sm text-neutral-600 sm:flex">
      <span
        aria-hidden="true"
        className={cn("h-2 w-2 rounded-full border border-black", state.ready ? "bg-black" : "bg-white")}
      />
      {state.text}
    </p>
  );
}
