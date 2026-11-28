# Story to Video

বাংলা বা English গল্প থেকে narrated 2D ভিডিও তৈরির সিস্টেম। পুরো পরিকল্পনা: `story-to-video-complete-plan.md`।
বর্তমান অবস্থা: Phase 1 থেকে Phase 6 (Foundation, Story Intelligence, Voice Engine, 2D Visual Engine, Timeline ও Video Rendering, GitHub Automation) সম্পন্ন (code level); Phase 7 (9:16 ও 1:1 পালিশ, character rigging, lip-sync, character-প্রতি voice) এবং Phase 8 (emotion model ও ElevenLabs voice, batch rendering, project template) সম্পন্ন (code level)। আসল ElevenLabs ও আসল GitHub-এ চালানো বাকি। বিস্তারিত `Progress.md`-তে।

কোনো Paid AI API ব্যবহার করা হয় না। LLM চলে নিজের মেশিনে Ollama দিয়ে; voice চলে নিজের মেশিনে Piper বা MMS দিয়ে; frame আঁকা হয় code দিয়ে (SVG), কোনো image model লাগে না।

## প্রয়োজনীয় জিনিস

- Python 3.10+
- Node.js 20+
- [Ollama](https://ollama.com) চালু অবস্থায়, এবং একটি model: `ollama pull qwen2.5:7b`
- FFmpeg (`ffmpeg` command): voice তৈরির জন্য। Frame-এর PNG-র জন্য FFmpeg-এ `librsvg` লাগে (বেশিরভাগ build-এ থাকে; না থাকলে শুধু SVG হয়)
- Voice model (Piper বা MMS): সেটআপ ও license সতর্কতা `docs/voice-engine.md`-এ। কিছু না থাকলে built-in placeholder voice দিয়ে pipeline চালানো যায়, কিন্তু সেটি কথা বলে না

Model ব্যবহারের আগে তার license ও commercial-use শর্ত যাচাই করুন (plan, rule 3)। অন্য model ব্যবহার করতে
`OLLAMA_MODEL` বদলান।

## Backend চালানো

```bash
cd apps/api
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp ../../.env.example .env
uvicorn app.main:app --reload --env-file .env
```

API docs: http://localhost:8000/docs

## Frontend চালানো

```bash
cd apps/web
npm install
cp .env.example .env.local
npm run dev
```

Web app: http://localhost:3000

Fonts (Hind Siliguri, Noto Serif Bengali) build এর সময় `next/font/google` দিয়ে নামানো হয়, তাই প্রথম
build-এ ইন্টারনেট লাগবে।

## Tests

```bash
cd apps/api
pytest            # অথবা: python -m unittest discover -s tests
```

## Endpoints (Phase 1 থেকে 5)

| Method | Path | কাজ |
| --- | --- | --- |
| GET | `/api/health` | API ও Ollama model-এর অবস্থা |
| POST, GET | `/api/projects` | Project তৈরি, তালিকা |
| GET, PUT, DELETE | `/api/projects/{id}` | Project দেখা, বদলানো, মোছা |
| POST | `/api/projects/{id}/analyze-story` | Ollama দিয়ে গল্প বিশ্লেষণ, validated Story JSON সংরক্ষণ |
| GET | `/api/projects/{id}/storyboard` | সংরক্ষিত Story JSON |
| PUT | `/api/projects/{id}/scenes/{scene_id}` | একটি scene সম্পাদনা (project ফেরত দেয়) |
| PUT | `/api/projects/{id}/characters/{character_id}` | একটি character (bible) সম্পাদনা |
| POST | `/api/projects/{id}/approve-storyboard` | Storyboard অনুমোদন; পরে edit করলে বাতিল |
| GET | `/api/voices` | সব voice ও তাদের availability |
| GET, POST, PUT | `/api/projects/{id}/voice/...` | Voice অবস্থা, generate, regenerate, segment override, character-প্রতি voice (`voice/cast`), audio |
| GET | `/api/projects/{id}/subtitles.srt` | Subtitle (সব scene-এর voice তৈরি থাকলে) |

| GET, POST, PUT, DELETE | `/api/projects/{id}/visual/...` | Frame অবস্থা, generate, scene-এর পছন্দ, SVG/PNG, composition, আপলোড করা ছবি |

| GET, PUT, POST | `/api/projects/{id}/render...`, `/api/render-jobs/...` | Timeline, render settings, render শুরু/থামানো/আবার, অবস্থা, log, ফাইল download |
| POST | `/api/github/check`, `/api/render-callbacks/github` | GitHub-এর সংযোগ পরীক্ষা; runner-এর সই-করা অগ্রগতি (ঐচ্ছিক) |
| POST, GET | `/api/render-batches`, `/api/render-batches/{id}` (`/cancel`, `/retry`) | Batch render (Phase 8) |
| GET, POST, PUT, DELETE | `/api/templates`, `/api/templates/{id}`, `/api/templates/{id}/projects` | Project template (Phase 8) |
| PUT, GET | `/api/projects/{id}/voice/emotion-model`, `/voice/credits`; `/api/voice/credits` | Emotion model ও ElevenLabs credit (Phase 8) |

Voice endpoint-এর পুরো তালিকা: `docs/voice-engine.md`। Visual: `docs/visual-engine.md`। Timeline ও render: `docs/render-engine.md`।

## ভিডিও render

Project page-এর "Video" অংশ থেকে, অথবা package থেকে command line-এ: `cd apps/api && python -m app.render_engine.cli PACKAGE_DIR OUT_DIR --quality preview`। FFmpeg-এ `libx264`, `aac` ও `librsvg` লাগে। বাংলা subtitle ছবিতে আঁকতে `assets/fonts/`-এ বাংলা-সক্ষম ফন্ট রাখুন (`assets/fonts/README.md`)। বিস্তারিত: `docs/render-engine.md`।

## GitHub Actions-এ render (Phase 6)

Video অংশে "GitHub" বেছে "Render on GitHub" চাপলে package GitHub-এ গিয়ে একটি runner-এ MP4 হয়ে ফিরে আসে; আপনার মেশিন শুধু package তোলে আর run-এর অবস্থা দেখে। লাগে: একটি private GitHub repository ও `.env`-এ `GITHUB_RENDER_TOKEN`, `GITHUB_RENDER_REPO`। পুরো setup, খরচের সীমা, ব্যর্থতায় কী ঘটে ও নিরাপত্তা: `docs/github-actions.md`। এটি আসল GitHub-এ এখনো চালানো হয়নি; কারণ ও কী যাচাই বাকি তা ওই নথির শেষে।

## Character-প্রতি voice, নড়াচড়া ও lip-sync (Phase 7)

Voice অংশে "Character voices" থেকে প্রতিটি কথা-বলা character-কে আলাদা voice দিন; narration "Narrator voice"-এই থাকে। Video অংশে "Character movement": `Full` হলে character-এর হাত-পা নড়ে, চোখ পিটপিট করে ও সংলাপে মুখ নড়ে (voice-এর জোর অনুযায়ী); `Basic` হলে শুধু শ্বাসের মতো ওঠানামা। Lip-sync শব্দ নয়, জোর মানে: আসল voice-এ কেমন লাগে নিজে দেখে নিন। বিস্তারিত ও সীমা: `docs/visual-engine.md`, `docs/render-engine.md`, `docs/voice-engine.md`।

## Emotion model, ElevenLabs, batch ও template (Phase 8)

- **Emotion model** (Voice Studio, "Emotion"): `Basic` (আগের মতো) বা `Contextual` (যতিচিহ্ন ও আশপাশের line দেখে সামান্য বদল)। `docs/voice-engine.md`।
- **ElevenLabs voice** (ঐচ্ছিক): `.env`-এ `ELEVENLABS_API_KEY`, `models/voices.json`-এ voice। **১ credit = ১ অক্ষর**, তাই free plan-এর 10,000 credit প্রায় 10,000 অক্ষর (আনুমানিক ১০ মিনিট), শব্দ নয়। Credit গোনা, সীমা ও cache সহ: `docs/voice-engine.md`।
- **Batch rendering** (`/batches`): কয়েকটি project এক-এক করে render; ব্যর্থ হলে বাকিরা চলে, থামানো ও "Render the rest again" আছে। `docs/render-engine.md`।
- **Project template**: নতুন project পাতায় "Start from a template"; project পাতার শেষে "Save as template"। `docs/templates.md`।

## Voice benchmark

কোনো voice আসল ভিডিওতে নেওয়ার আগে: `cd apps/api && python -m tools.benchmark_tts --voice <voice-id>`। নিয়ম `docs/voice-engine.md`-এ।

## Story JSON

Schema-র একমাত্র source: `apps/api/app/schemas/story.py`। Frontend type `apps/web/src/types/story.ts`
তার প্রতিলিপি; দুটি একসঙ্গে বদলাতে হবে।
