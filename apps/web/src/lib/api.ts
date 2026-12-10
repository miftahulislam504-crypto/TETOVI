import type {
  AnalyzeStart,
  Job,
  LlmHealth,
  Project,
  ProjectInput,
  ProjectSummary,
  StoryboardCheck,
  StoryStats,
} from "@/types/project";
import type { SystemCheckReport } from "@/types/system";
import type { Character, Scene } from "@/types/story";
import type {
  AssetKind,
  GenerateVisualResponse,
  VisualAsset,
  VisualChoices,
  VisualState,
} from "@/types/visual";
import type { Batch, BatchInput, BatchSummary } from "@/types/batch";
import type { Executor, GitHubCheck, QualityId, RenderJob, RenderOverview, RenderSettingsPatch } from "@/types/render";
import type { ProjectFromTemplate, ProjectTemplate, UseTemplateInput } from "@/types/template";
import type {
  CastSuggestion,
  Credits,
  EmotionModel,
  EnglishWords,
  PronunciationEntries,
  GenerateVoiceResponse,
  SegmentOverrides,
  VoiceCredits,
  VoiceList,
  VoiceState,
  VoiceTest,
} from "@/types/voice";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  /** The structured part of the error, when the API sent one (for example the reasons an approval is blocked). */
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        const { msg, loc } = item as { msg?: unknown; loc?: unknown[] };
        if (typeof msg !== "string") return null;
        const field = Array.isArray(loc) ? loc.filter((part) => part !== "body").join(" ") : "";
        return field ? `${field}: ${msg}` : msg;
      })
      .filter((message): message is string => message !== null);
    if (messages.length > 0) return messages.join(" ");
  }
  const message = (detail as { message?: unknown } | null)?.message;
  if (typeof message === "string") return message;
  // A bare gateway error has no body of ours: the API, or the proxy in front of it, did not answer.
  if (status === 502 || status === 503 || status === 504) {
    return `The API did not answer properly (status ${status}). The server may be down or restarting, or a proxy in front of it gave up waiting. Open System check to see what is missing, then try again.`;
  }
  return `The request failed with status ${status}.`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, `Cannot reach the API at ${API_URL}. Check that the backend is running.`);
  }
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // The error response had no JSON body.
    }
    throw new ApiError(
      response.status,
      describeError(response.status, body),
      (body as { detail?: unknown } | null)?.detail,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  health: () => request<LlmHealth>("/api/health"),
  systemCheck: () => request<SystemCheckReport>("/api/system-check"),
  listProjects: () => request<ProjectSummary[]>("/api/projects"),
  getProject: (id: string) => request<Project>(`/api/projects/${id}`),
  createProject: (input: ProjectInput) =>
    request<Project>("/api/projects", { method: "POST", body: JSON.stringify(input) }),
  updateProject: (id: string, input: ProjectInput) =>
    request<Project>(`/api/projects/${id}`, { method: "PUT", body: JSON.stringify(input) }),
  deleteProject: (id: string) => request<void>(`/api/projects/${id}`, { method: "DELETE" }),
  analyzeStory: (id: string) =>
    request<AnalyzeStart>(`/api/projects/${id}/analyze-story`, { method: "POST" }),
  getJob: (jobId: string) => request<Job>(`/api/generation-jobs/${jobId}`),
  cancelJob: (jobId: string) => request<Job>(`/api/generation-jobs/${jobId}/cancel`, { method: "POST" }),
  activeJobs: (projectId: string, kind?: string) =>
    request<Job[]>(`/api/projects/${projectId}/generation-jobs${kind ? `?kind=${kind}` : ""}`),
  vocabulary: () => request<Record<string, { id: string; label: string; art: "exact" | "close" | "none" }[]>>("/api/vocabulary"),
  storyStats: (id: string) => request<StoryStats>(`/api/projects/${id}/story-stats`),
  updateScene: (id: string, scene: Scene) =>
    request<Project>(`/api/projects/${id}/scenes/${scene.id}`, { method: "PUT", body: JSON.stringify(scene) }),
  /** Phase 14: add a scene with your own narration, after another scene (or at the end). */
  addScene: (id: string, body: { narration: string; title?: string; after?: string | null }) =>
    request<Project>(`/api/projects/${id}/scenes`, { method: "POST", body: JSON.stringify(body) }),
  deleteScene: (id: string, sceneId: string) =>
    request<Project>(`/api/projects/${id}/scenes/${sceneId}`, { method: "DELETE" }),
  moveScene: (id: string, sceneId: string, direction: "up" | "down") =>
    request<Project>(`/api/projects/${id}/scenes/${sceneId}/move`, { method: "POST", body: JSON.stringify({ direction }) }),
  updateCharacter: (id: string, character: Character) =>
    request<Project>(`/api/projects/${id}/characters/${character.id}`, {
      method: "PUT",
      body: JSON.stringify(character),
    }),
  storyboardCheck: (id: string) => request<StoryboardCheck>(`/api/projects/${id}/storyboard-check`),
  approveStoryboard: (id: string, acceptProblems = false) =>
    request<Project>(`/api/projects/${id}/approve-storyboard`, {
      method: "POST",
      body: JSON.stringify({ accept_problems: acceptProblems }),
    }),
  listVoices: () => request<VoiceList>("/api/voices"),
  getVoiceState: (id: string) => request<VoiceState>(`/api/projects/${id}/voice`),
  generateVoice: (id: string, body: { scene_id?: string; force?: boolean } = {}) =>
    request<GenerateVoiceResponse>(`/api/projects/${id}/voice/generate`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  regenerateSegment: (id: string, segmentId: string) =>
    request<GenerateVoiceResponse>(`/api/projects/${id}/voice/segments/${segmentId}/regenerate`, {
      method: "POST",
    }),
  setSegmentOverrides: (id: string, segmentId: string, overrides: SegmentOverrides) =>
    request<VoiceState>(`/api/projects/${id}/voice/segments/${segmentId}`, {
      method: "PUT",
      body: JSON.stringify(overrides),
    }),
  /** Replaces the whole cast: a character missing here, or null, uses the narrator's voice. */
  setVoiceCast: (id: string, voices: Record<string, string | null>) =>
    request<VoiceState>(`/api/projects/${id}/voice/cast`, { method: "PUT", body: JSON.stringify({ voices }) }),
  setEmotionModel: (id: string, emotionModel: EmotionModel) =>
    request<VoiceState>(`/api/projects/${id}/voice/emotion-model`, {
      method: "PUT",
      body: JSON.stringify({ emotion_model: emotionModel }),
    }),
  setEnglishWords: (id: string, englishWords: EnglishWords) =>
    request<VoiceState>(`/api/projects/${id}/voice/english-words`, {
      method: "PUT",
      body: JSON.stringify({ english_words: englishWords }),
    }),
  getPronunciation: () => request<{ entries: PronunciationEntries }>("/api/voice/pronunciation"),
  /** Replaces the whole dictionary. Lines whose spoken form changes become outdated. */
  savePronunciation: (entries: PronunciationEntries) =>
    request<{ entries: PronunciationEntries }>("/api/voice/pronunciation", {
      method: "PUT",
      body: JSON.stringify({ entries }),
    }),
  /** What generating the pending lines would cost on a metered voice, and what is left. */
  /** A proposed voice for each character, from the gender and age in the story. Saves nothing. */
  getCastSuggestion: (id: string) => request<CastSuggestion[]>(`/api/projects/${id}/voice/cast-suggestion`),
  getVoiceTest: (voiceId: string) => request<VoiceTest>(`/api/voices/${encodeURIComponent(voiceId)}/test`),
  /** Speaks the three test lines. A metered voice needs allowCredits. */
  makeVoiceTest: (voiceId: string, allowCredits = false) =>
    request<VoiceTest>(`/api/voices/${encodeURIComponent(voiceId)}/test`, {
      method: "POST",
      body: JSON.stringify({ allow_credits: allowCredits }),
    }),
  rateVoice: (voiceId: string, score: number, note: string) =>
    request<VoiceTest>(`/api/voices/${encodeURIComponent(voiceId)}/rating`, {
      method: "PUT",
      body: JSON.stringify({ score, note }),
    }),
  clearVoiceRating: (voiceId: string) =>
    request<VoiceTest>(`/api/voices/${encodeURIComponent(voiceId)}/rating`, { method: "DELETE" }),
  getVoiceCredits: (id: string) => request<VoiceCredits>(`/api/projects/${id}/voice/credits`),
  /** Copies the number from the voice service's own dashboard into this machine's count. */
  setCreditsUsed: (used: number) =>
    request<Credits>("/api/voice/credits", { method: "PUT", body: JSON.stringify({ used }) }),
  getVisualState: (id: string) => request<VisualState>(`/api/projects/${id}/visual`),
  generateVisuals: (id: string, body: { scene_id?: string; force?: boolean } = {}) =>
    request<GenerateVisualResponse>(`/api/projects/${id}/visual/generate`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  setSceneVisual: (id: string, sceneId: string, choices: VisualChoices) =>
    request<VisualState>(`/api/projects/${id}/visual/scenes/${sceneId}`, {
      method: "PUT",
      body: JSON.stringify(choices),
    }),
  /** The image is sent as the raw request body; its type is judged by the server from the bytes. */
  uploadVisualAsset: (id: string, kind: AssetKind, file: File) =>
    request<VisualAsset>(
      `/api/projects/${id}/visual/assets?kind=${kind}&filename=${encodeURIComponent(file.name)}`,
      { method: "PUT", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } },
    ),
  deleteVisualAsset: (id: string, assetId: string) =>
    request<void>(`/api/projects/${id}/visual/assets/${assetId}`, { method: "DELETE" }),
  getRenderOverview: (id: string) => request<RenderOverview>(`/api/projects/${id}/render`),
  setRenderSettings: (id: string, patch: RenderSettingsPatch) =>
    request<RenderOverview>(`/api/projects/${id}/render/settings`, { method: "PUT", body: JSON.stringify(patch) }),
  startRender: (id: string, quality: QualityId, executor: Executor = "local") =>
    request<RenderJob>(`/api/projects/${id}/render`, { method: "POST", body: JSON.stringify({ quality, executor }) }),
  /** Asks GitHub whether the token can see the repository, the branch and the workflow. */
  checkGitHub: () => request<GitHubCheck>("/api/github/check", { method: "POST" }),
  getRenderJob: (jobId: string) => request<RenderJob>(`/api/render-jobs/${jobId}`),
  cancelRender: (jobId: string) => request<RenderJob>(`/api/render-jobs/${jobId}/cancel`, { method: "POST" }),
  retryRender: (jobId: string) => request<RenderJob>(`/api/render-jobs/${jobId}/retry`, { method: "POST" }),
  listBatches: () => request<BatchSummary[]>("/api/render-batches"),
  getBatch: (id: string) => request<Batch>(`/api/render-batches/${id}`),
  createBatch: (input: BatchInput) =>
    request<Batch>("/api/render-batches", { method: "POST", body: JSON.stringify(input) }),
  cancelBatch: (id: string) => request<Batch>(`/api/render-batches/${id}/cancel`, { method: "POST" }),
  /** A new batch of everything in this one that did not succeed. */
  retryBatch: (id: string) => request<Batch>(`/api/render-batches/${id}/retry`, { method: "POST" }),
  listTemplates: () => request<ProjectTemplate[]>("/api/templates"),
  saveTemplate: (input: { project_id: string; name: string; description?: string }) =>
    request<ProjectTemplate>("/api/templates", { method: "POST", body: JSON.stringify(input) }),
  deleteTemplate: (id: string) => request<void>(`/api/templates/${id}`, { method: "DELETE" }),
  useTemplate: (id: string, input: UseTemplateInput) =>
    request<ProjectFromTemplate>(`/api/templates/${id}/projects`, { method: "POST", body: JSON.stringify(input) }),
};

/** Audio and subtitle files are fetched by the browser directly, so they are plain URLs. */
export const files = {
  segmentAudio: (id: string, segmentId: string, version: string | null) =>
    `${API_URL}/api/projects/${id}/voice/segments/${segmentId}/audio?v=${version ?? ""}`,
  sceneAudio: (id: string, sceneId: string, version: string) =>
    `${API_URL}/api/projects/${id}/voice/scenes/${sceneId}/audio?v=${version}`,
  /** One of the three test lines of a voice. `version` changes when the lines are made again. */
  voiceTest: (voiceId: string, number: number, version: string) =>
    `${API_URL}/api/voices/${encodeURIComponent(voiceId)}/test/${number}/audio?v=${encodeURIComponent(version)}`,
  subtitles: (id: string) => `${API_URL}/api/projects/${id}/subtitles.srt`,
  /** `progress` 0 is the start of the camera move and 1 the end; `animated` is a looping preview. */
  frameSvg: (id: string, sceneId: string, options: { progress?: number; animated?: boolean; version: string }) =>
    `${API_URL}/api/projects/${id}/visual/scenes/${sceneId}/frame.svg` +
    `?progress=${options.progress ?? 0}&animated=${options.animated ? "true" : "false"}&v=${options.version}`,
  framePng: (id: string, sceneId: string, version: string) =>
    `${API_URL}/api/projects/${id}/visual/scenes/${sceneId}/frame.png?v=${version}`,
  visualAsset: (id: string, assetId: string, version: string) =>
    `${API_URL}/api/projects/${id}/visual/assets/${assetId}?v=${version}`,
  /** A file of a finished render. The server supports byte ranges, so a <video> can seek in it. */
  renderFile: (jobId: string, name: string, download = false) =>
    `${API_URL}/api/render-jobs/${jobId}/files/${name}${download ? "?download=true" : ""}`,
  renderLog: (jobId: string) => `${API_URL}/api/render-jobs/${jobId}/log`,
};
