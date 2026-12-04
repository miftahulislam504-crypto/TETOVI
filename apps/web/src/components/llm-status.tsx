"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

type State = { ready: boolean; text: string; hint?: string } | null;

/** Filled dot: the local model is ready. Hollow dot: it is not. */
export function LlmStatus() {
  const [state, setState] = useState<State>(null);

  useEffect(() => {
    let active = true;
    api
      .health()
      .then(({ ollama, model_hint, provider, cloud }) => {
        if (!active) return;
        if (!ollama.reachable) setState({ ready: false, text: cloud ? "Cannot reach Groq" : "Model offline" });
        else if (!ollama.model_available)
          setState({ ready: false, text: cloud ? "Groq key or model not usable" : "Model not installed", hint: ollama.detail });
        else if (cloud)
          setState({ ready: true, text: `${ollama.model} on ${provider ?? "cloud"}, story text is sent there`, hint: model_hint.summary });
        else if (model_hint.level === "tags_only")
          setState({ ready: true, text: `${ollama.model} ready, short English tags only`, hint: model_hint.summary });
        else setState({ ready: true, text: `${ollama.model} ready`, hint: model_hint.summary });
      })
      .catch(() => active && setState({ ready: false, text: "API offline" }));
    return () => {
      active = false;
    };
  }, []);

  if (!state) return null;
  return (
    <p title={state.hint} className="hidden items-center gap-2 text-sm text-neutral-600 sm:flex">
      <span
        aria-hidden="true"
        className={cn("h-2 w-2 rounded-full border border-black", state.ready ? "bg-black" : "bg-white")}
      />
      {state.text}
    </p>
  );
}
