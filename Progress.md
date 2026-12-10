# Progress

## Phase 1 --- Foundation: সম্পন্ন (code level)

Deliverable: Story input থেকে validated scene JSON।

- [x] Monorepo ও folder structure (plan-এর section 9 অনুযায়ী; পরের phase-এর folder `.gitkeep` সহ)
- [x] FastAPI backend: config, SQLite, project CRUD, health endpoint
- [x] SQLite schema: `projects`, `generation_jobs` (status, attempts, error সংরক্ষণ; plan rule 11)
- [x] Ollama adapter (`LLMClient` interface, stdlib HTTP, structured-output schema পাঠায়)
- [x] Story JSON schema (Pydantic): Story, Character, Scene, DialogueLine, enum ও cross-reference validation
- [x] Story analyzer: JSON extraction, schema validation, error feedback সহ সীমিত retry
- [x] Next.js frontend: Dashboard, New project, Project page (Generate storyboard, read-only storyboard view)
- [x] সাদা-কালো UI, emoji নেই

### Tests

| Suite | অবস্থা |
| --- | --- |
| `test_json_extract`, `test_repository`, `test_ollama_client` (25 test) | চালানো হয়েছে, সব pass |
| `test_story_schema`, `test_story_analyzer`, `test_api_projects` (33 test) | লেখা আছে, **চালানো হয়নি**: এই পরিবেশে pydantic, fastapi, httpx নেই এবং network বন্ধ। এখানে skip হয়েছে |
| Frontend | `npm install` ও `next build` চালানো হয়নি (network বন্ধ)। TypeScript syntax check করা হয়েছে: syntax error নেই |

নিজের মেশিনে প্রথমে চালান: `cd apps/api && pip install -r requirements-dev.txt && pytest`। এই 33 test-ই
Pydantic/FastAPI কোডের প্রথম আসল যাচাই।

### সিদ্ধান্ত

- Story engine `apps/api/app/story_engine/`-এ আছে, `services/story-engine/`-এ নয়: hyphen থাকা folder Python-এ import করা যায় না। `services/README.md` দেখুন।
- `PUT /projects/{id}` পুরো project বদলায়। গল্পের text বা language বদলালে storyboard মুছে project `draft`-এ ফেরে, কারণ storyboard গল্প থেকে তৈরি।
- `analyze-story` synchronous। Ollama অনুপস্থিত হলে 503, model error বা অবৈধ output (retry শেষে) হলে 502।
- Frontend type আপাতত `apps/web/src/types/story.ts`-এ; `packages/shared-types` Phase 5-6-এ render contract-এর সঙ্গে ব্যবহার হবে।
- Voice নির্বাচন project form-এ নেই: Phase 3-এর আগে কোনো voice নেই। DB-তে `voice_id` column আছে।
- Default model `qwen2.5:7b` (env দিয়ে বদলানো যায়)। License যাচাই এখনও বাকি।

### Phase 1-এ করা হয়নি (ইচ্ছাকৃত)

Character Bible, Scene edit (`PUT /scenes/{id}`), Storyboard editor: Phase 2। Voice: Phase 3।

## Phase 2 --- Story Intelligence: সম্পন্ন (code level)

Deliverable: সম্পাদনাযোগ্য Storyboard।

- [x] Story analysis prompt: Character Bible, scene ও emotion/camera/transition নিয়ম, একটি উদাহরণ JSON (`story_engine/prompts.py`)
- [x] Character Bible: `Character`-এ `hair`, `clothing`, `colors`, `distinctive_features` যোগ (সবগুলো default সহ, তাই Phase 1-এর সংরক্ষিত storyboard এখনও valid)
- [x] Generation-time quality check: `character_builder.bible_problems`, `scene_builder.scene_problems` (bible অসম্পূর্ণ, scene id ক্রম ভুল, speaker `characters_present`-এ নেই)
- [x] Analyzer: schema ভুল বা quality সমস্যা হলে error জানিয়ে retry; retry শেষে schema-valid story থাকলে সেটি `warnings` সহ ফেরত
- [x] LLM-কে পাঠানো schema-তে সব field required (`story_engine/llm_schema.py`), যাতে camera, characters_present, bible field বাদ না পড়ে
- [x] Edit API: `PUT /projects/{id}/scenes/{scene_id}`, `PUT /projects/{id}/characters/{character_id}` (পুরো Story আবার validate হয়)
- [x] Approve API: `POST /projects/{id}/approve-storyboard`; কোনো edit বা regenerate করলে approval বাতিল (status ফেরে `analyzed`)
- [x] UI: scene ও character inline editor, dialogue যোগ/মোছা, warnings দেখানো, Approve বাটন, regenerate-এর আগে confirm
- [x] ছোট সংশোধন: select-এ chevron (আগে `appearance-none` এ তীর হারিয়েছিল), API error-এ field নাম দেখানো

### Tests

| Suite | অবস্থা |
| --- | --- |
| `test_json_extract`, `test_repository` (+2 নতুন), `test_ollama_client`, `test_llm_schema` (নতুন) = 30 test | চালানো হয়েছে, সব pass |
| `test_story_schema`, `test_story_analyzer`, `test_story_quality`, `test_story_editing`, `test_api_projects`, `test_api_storyboard` = 63 test | লেখা আছে, **চালানো হয়নি**: pydantic, fastapi, httpx নেই এবং network বন্ধ |
| Frontend | `npm install`/`next build` চালানো হয়নি। TypeScript syntax check: error নেই। React/Next type না থাকায় type-level check হয়নি |

নিজের মেশিনে: `cd apps/api && pip install -r requirements-dev.txt && pytest`।

### সিদ্ধান্ত

- Generation এখনও এক ধাপে (এক LLM call)। Plan-এর `scene_builder.py` / `character_builder.py` এখন prompt নিয়ম ও check বহন করে, আলাদা generation ধাপ নয়। বাস্তব model দিয়ে দেখে দরকার হলে দুই ধাপে ভাগ করা হবে।
- Retry শেষেও quality সমস্যা থাকলে 502 নয়, warning সহ storyboard দেওয়া হয়, যাতে user editor-এ ঠিক করতে পারে।
- Edit-এর পর approval বাতিল হয়; regenerate করলে edit ও approval দুটোই হারায় (UI আগে confirm করে)।
- Edit endpoint পুরো project ফেরত দেয় (status সহ)।

### Phase 2-এ করা হয়নি

- Scene যোগ, মোছা, ক্রম বদল: plan-এ এটি Storyboard Editor (Phase 4)-এর অংশ। Scene id `scene-001...` ক্রমিক হওয়ায় এতে renumbering লাগবে।
- Character asset (pose, expression): Phase 4।
- `qwen2.5:7b` সত্যিই সব bible field ভরে কি না, তা বাস্তবে যাচাই হয়নি।

## Phase 3 --- Voice Engine: সম্পন্ন (code level)

Deliverable: Scene অনুযায়ী narration audio।

- [x] TTS adapter interface (`app/tts/base.py`, `TTSEngine` Protocol; `LLMClient`-এর মতো): Piper (command line), MMS-TTS (transformers, lazy load), placeholder (শুধু development)
- [x] Voice registry: `models/voices.json` (+ `voices.example.json`), প্রতিটি voice-এ `verified` ও `license`; ভুল config স্পষ্ট বার্তাসহ বাতিল
- [x] Text normalization ও chunking: quote/dash/ellipsis/বিরামচিহ্ন ঠিক করা, শেষে `।` বা `.` যোগ, sentence ভাগ (সংক্ষেপ যেমন `Mr.` ও দশমিক সংখ্যা না ভেঙে), লম্বা বাক্য comma তারপর শব্দে ভাগ
- [x] Emotion/prosody: 10 emotion-এর preset (speed, pitch, gain, pause), intensity, segment-ভিত্তিক override, সীমা (clamp)
- [x] Audio: FFmpeg দিয়ে 24 kHz mono, দুই প্রান্তের silence ছাঁটা, speed/pitch/gain, limiter; chunk জোড়া (sentence gap), scene mix (pause সহ)
- [x] Segment plan (`planner.py`): narration আগে, তারপর dialogue; audio hash দিয়ে "outdated" শনাক্ত (Storyboard বদলালে বা voice/speed/pitch বদলালে)
- [x] Subtitle: chunk-এর মাপা সময় থেকে cue, লম্বা chunk ভাগ ও দুই লাইনে wrap, SRT
- [x] DB: নতুন `audio_segments` table (পুরোনো database-এ `init_db` নিজেই যোগ করে); job `generate_voice` হিসেবে `generation_jobs`-এ
- [x] API: voice তালিকা, অবস্থা, generate (scene বা সব), segment regenerate, override, segment/scene audio (Range সহ), SRT
- [x] UI: Voice অংশ (voice নির্বাচন, scene ধরে generate ও অগ্রগতি, প্লেয়ার, regenerate, voice adjust, SRT download); সাদা-কালো, emoji নেই
- [x] Benchmark tool `python -m tools.benchmark_tts` ও নিয়ম `docs/voice-engine.md`-এ
- [x] ছোট পরিবর্তন: project মুছলে তার audio folder-ও মোছে (`routers/projects.py`)

### Tests

| Suite | অবস্থা |
| --- | --- |
| Phase 3-এর নতুন test: `test_voice_text`, `test_voice_emotion`, `test_voice_planner`, `test_voice_subtitles`, `test_voice_audio`, `test_tts_adapters`, `test_audio_repository`, `test_voice_service`, `test_audio_http`, `test_benchmark_tool` | চালানো হয়েছে, সব pass (FFmpeg লাগা test এখানে সত্যিকারের FFmpeg দিয়ে চলেছে) |
| `test_api_voice` (9 test) | লেখা আছে, **চালানো হয়নি**: fastapi, pydantic, httpx নেই এবং network বন্ধ। Router-এর কোড পাতলা stub দিয়ে সরাসরি ডাকা হয়েছে (সব path, status code, response-এর key schema-র সঙ্গে মিলিয়ে), কিন্তু আসল FastAPI-র request/response validation যাচাই হয়নি |
| Phase 1-2-এর test | আগের মতো: যেগুলো আগে এখানে চলত সেগুলো এখনও pass; বাকিগুলো (pydantic/fastapi লাগে) skip |
| Frontend | `npm install`/`next build` চালানো হয়নি। নতুন ফাইলের TypeScript syntax ও type পরীক্ষা হয়েছে React ও utility-র পাতলা type-stub দিয়ে: error নেই। আসল React/Next type দিয়ে হয়নি |

নিজের মেশিনে: `cd apps/api && pip install -r requirements-dev.txt && pytest`। Phase 1-2-এর 63 test ও নতুন
`test_api_voice`-ই Pydantic/FastAPI কোডের প্রথম আসল যাচাই।

### সিদ্ধান্ত

- Voice engine `apps/api/app/voice_engine/`-এ, adapter `apps/api/app/tts/`-এ (hyphen-folder import সমস্যা, Phase 1-এর সিদ্ধান্তের মতো)।
- Voice generation শুধু **approved** Storyboard থেকে। Edit করলে approval বাতিল (Phase 2-র নিয়ম), তাই আবার approve করে generate করতে হয়; আগের audio দেখা ও বাজানো যায়, "Outdated" চিহ্নসহ।
- Voice নির্বাচন Voice অংশে (project form-এ নয়), `PUT /projects/{id}`-এর মাধ্যমে `voice_id` সংরক্ষণ। Voice-এর ভাষা project-এর ভাষার সঙ্গে না মিললে 422।
- Pitch সরানো `asetrate` দিয়ে (সবসময় পাওয়া যায়, কিন্তু বড় সরানোয় কৃত্রিম)। `rubberband` filter থাকলে ভালো মান পাওয়া যেত; এখনও যোগ করা হয়নি।
- Emotion সম্পূর্ণ prosody অনুকরণ: Piper বা MMS-এ native emotion নেই। Native emotion-সমর্থী model এলে adapter interface-এ যোগ করতে হবে।
- দুটি জিনিস FFmpeg-এ ধরা পড়েছিল ও ঠিক করা হয়েছে: `alimiter` ডিফল্টে আউটপুট 0 dB-তে তুলে দেয় (`level=disabled` লাগে), তাই test দিয়ে clipping না হওয়া যাচাই করা হয়েছে।

### License ফলাফল (বাস্তবে যাচাই করা)

- `facebook/mms-tts-ben`: Hugging Face model card-এ **CC-BY-NC 4.0** (non-commercial)। Commercial ব্যবহারে নেওয়া যাবে না।
- Piper-এ বাংলা voice আছে: `bn_BD-google-medium`; একটি third-party mirror-এ license CC BY-SA 4.0, 16 speaker। মূল MODEL_CARD এখনও মিলিয়ে দেখা হয়নি।

### Phase 3-এ করা হয়নি

- **বাংলা উচ্চারণ benchmark চালানো হয়নি**: কোনো voice `verified` নয়। Plan-এর rule 4 অনুযায়ী production voice নির্বাচন বাকি; আপনার মেশিনে `tools.benchmark_tts` চালিয়ে একজন বাংলাভাষীকে শুনে নম্বর দিতে হবে।
- Piper ও MMS adapter বাস্তব model দিয়ে চালানো হয়নি।
- সংখ্যা থেকে কথা (number expansion), word-level emphasis, loudness সমান করা।
- Character-ভিত্তিক আলাদা voice: Phase 7।
- Background music ও sound effect: Phase 5।
## Phase 4 --- 2D Visual Engine: সম্পন্ন (code level)

Deliverable: Scene অনুযায়ী consistent 2D frames।

- [x] Asset library (code দিয়ে আঁকা SVG, কোনো image model বা external API ছাড়া): 10 background, 10 prop, 3 weather, Character Bible থেকে আঁকা figure (4 বয়স, 4 পোশাক, 6 চুলের ধরন, দাড়ি, চশমা, টুপি; 10 expression, 3 pose)
- [x] Character consistency: চেহারা (`CharacterProfile`) শুধু Character Bible থেকে, scene থেকে নয়; সব scene-এ একই। কিছু না লেখা থাকলে character id থেকে স্থির রং
- [x] Composition (`composer.py`): scene থেকে background/prop/weather বাছাই (লেখা পড়ে, বাংলা শব্দসহ), character template (`empty`, `solo`, `duo`, `trio`, `group`), তিন aspect ratio, speaker-এর expression তার dialogue-এর emotion থেকে
- [x] Motion plan (`motion.py`): camera keyframe (pan, tilt, zoom, static), parallax স্তর, idle ওঠানামা, transition in/out; progress 0..1
- [x] SVG renderer (`svg.py`): still frame (শুরু/শেষ, `progress` দিয়ে) ও animated preview (CSS keyframe, loop); স্তর আলাদা group (`layer-sky`, `layer-far`, ... `character-<id>`)
- [x] PNG: FFmpeg-এর `librsvg` দিয়ে (নতুন dependency নয়); না থাকলে বাদ, SVG ঠিক থাকে
- [x] Frame ফাইল লেখা (`storage/frames/<project>/scenes/`), hash দিয়ে "outdated" শনাক্ত (Storyboard, character, আগের scene-এর transition, পছন্দ বা আপলোড করা ছবি বদলালে)
- [x] Asset replacement: scene-ভিত্তিক পছন্দ (background, prop, weather, expression/pose/facing, character-এর ক্রম) ও নিজের ছবি আপলোড (PNG/JPEG/WebP, 6 MB, SVG নয়)
- [x] DB: নতুন `scene_visuals` ও `visual_assets` table (পুরোনো database-এ `init_db` নিজেই যোগ করে); job `generate_visuals` হিসেবে `generation_jobs`-এ
- [x] API: অবস্থা, generate, পছন্দ, composition, SVG/PNG, ছবি আপলোড/দেখা/মোছা (`docs/visual-engine.md`)
- [x] UI: project page-এর "Visuals" অংশ: character চেহারার সারাংশ, scene ধরে frame preview (Start / End / Motion), generate ও অগ্রগতি, "Edit look" (background, prop, weather, expression, pose, facing, ক্রম, ছবি আপলোড), SVG/PNG খোলা; সাদা-কালো, emoji নেই
- [x] ছোট পরিবর্তন: project মুছলে তার frame folder-ও মোছে (`routers/projects.py`); `FRAMES_DIR` setting

### Tests

| Suite | অবস্থা |
| --- | --- |
| `test_visual_library` (13), `test_visual_characters` (12), `test_visual_composer` (22), `test_visual_motion` (12), `test_visual_svg` (17), `test_visual_service` (23) = 99 test | চালানো হয়েছে, সব pass। Service ও SVG test সত্যিকারের SQLite ও FFmpeg দিয়ে চলেছে (PNG-র মাপ 3 ratio-তে মিলিয়ে) |
| `test_api_visual` (12 test) | লেখা আছে, **চালানো হয়নি**: fastapi, pydantic, httpx নেই এবং network বন্ধ। Router-এর কোড পাতলা stub দিয়ে সরাসরি ডাকা হয়েছে (সব path, status code, header, response-এর key schema-র সঙ্গে মিলিয়ে), কিন্তু আসল FastAPI-র validation (যেমন `progress=2` থেকে 422) যাচাই হয়নি |
| পুরো backend suite | 328 test: 243 চলেছে, সব pass; 85 skip (pydantic/fastapi লাগে)। আগের phase-এর কিছু ভাঙেনি |
| ছবি যাচাই | 10 background x বিভিন্ন সময় ও emotion, তিন aspect ratio, বৃষ্টি, 10 expression: FFmpeg দিয়ে PNG করে নিজে দেখা হয়েছে। Animated preview headless Chromium-এ চালিয়ে দেখা হয়েছে: সময়ের সঙ্গে ছবি সত্যিই সরে ও parallax কাজ করে, শুরু ও শেষ still-এর সঙ্গে মেলে |
| Frontend | `npm install`/`next build` চালানো হয়নি। নতুন ফাইলের type পরীক্ষা হয়েছে React-এর পাতলা type-stub দিয়ে: আসল error নেই (stub-এর সীমাবদ্ধতায় আসা ভুল সতর্কবার্তা বাদে)। আসল React/Next type দিয়ে হয়নি, এবং UI কখনো browser-এ খুলে দেখা হয়নি |

নিজের মেশিনে: `cd apps/api && pip install -r requirements-dev.txt && pytest`। Phase 1-3-এর skip হওয়া test ও নতুন
`test_api_visual`-ই Pydantic/FastAPI কোডের প্রথম আসল যাচাই।

### পরীক্ষায় ধরা পড়া ও ঠিক করা ভুল

- FFmpeg-এ SVG decoder-এর নাম `librsvg` (codec `svg`); আমি `svg` খুঁজছিলাম, ফলে PNG কখনোই তৈরি হতো না। Test skip হওয়া দেখে ধরা পড়েছে, ঠিক করা হয়েছে।
- Frame-এর প্রান্তে বসানো গাছের গুঁড়ি, কাঁটাগাছ, লাইট-পোস্ট, বেড়া আঁকা হয়েছিল margin-এ (পর্দার বাইরে); দৃশ্যমান জায়গায় আনা হয়েছে।
- টুপির কানা চোখের ভুরু ঢেকে দিচ্ছিল; ভুরুর ওপরে তোলা হয়েছে।
- Scene-এর cast বদলালে পুরোনো সংরক্ষিত character ক্রম crash করাতে পারত; এখন ক্রম না মিললে উপেক্ষা করা হয় (test সহ)।
- বাংলা `বন` ("জঙ্গল") শব্দ `জীবন`-এর ভেতরে মিলে যাচ্ছিল; শব্দের শুরুতে মিললেই ধরা হয়।

### সিদ্ধান্ত

- Visual engine `apps/api/app/visual_engine/`-এ (hyphen-folder সমস্যা, আগের phase-এর সিদ্ধান্তের মতো)।
- Frame প্রতিবার Storyboard থেকে নতুন করে নির্ধারিত; DB-তে শুধু user-এর পছন্দ ও শেষ লেখা frame-এর hash। তাই voice-এর মতোই "Outdated" নিজে শনাক্ত হয়।
- Visual-এর জন্য Storyboard **approve** করা লাগে না (voice-এর মতো নয়): frame সস্তা, নির্ধারিত, আর edit-এর সময় preview দেখাই কাজের। Approval লাগবে render-এর আগে (Phase 5-6)।
- SVG-ই মূল frame; PNG ঐচ্ছিক। Phase 5 SVG বা composition/motion plan থেকে আঁকতে পারবে।
- আপলোডে SVG নেওয়া হয় না (script-এর ঝুঁকি); ছবি SVG-র ভেতরে data URI হয়ে বসে।
- `static` camera-তেও 2% ধীর drift রাখা হয়েছে, যাতে ছবি জমে না যায়।
- Scene-এর `transition` ধরা হয়েছে "এই scene থেকে পরেরটিতে যাওয়া" (Phase 2-এর prompt-এর সংজ্ঞা অনুযায়ী); তাই `transition_in` আসে আগের scene থেকে।
- Scene-দৈর্ঘ্য এখন `estimated_duration_seconds`; motion progress 0..1-এ লেখা, তাই Phase 5-এ voice-এর আসল দৈর্ঘ্য বসালেই চলবে।
- Free API ব্যবহারের অনুমতি থাকলেও visual-এ কিছু লাগেনি: সব local ও offline।

### Phase 4-এ করা হয়নি

- **Scene reorder, যোগ ও মোছা**: plan-এর Storyboard Editor-এ আছে, কিন্তু scene id (`scene-001...`) ক্রমিক এবং voice audio, hash ও পছন্দ সেই id ধরে চলে। Renumbering করলে এগুলো এলোমেলো হয়; আলাদা করে নকশা করা দরকার।
- Character rigging, lip-sync, চলার animation: Phase 7।
- আপলোড করা ছবি render package-এ আলাদা ফাইল হিসেবে: Phase 5।
- Remotion-এ motion plan পড়ে আঁকা: Phase 5। Preview ও ভিডিওর motion পাশাপাশি মিলিয়ে দেখা বাকি।
- UI-র চেহারা বা frame-এর সৌন্দর্য আপনার চোখে যাচাই হয়নি; আমি শুধু আঁকা ছবি নিজে দেখেছি।
- Background-এর পানির রং (ঘোলা বাদামি নদী) বা আরও গাছপালার ধরন: এখন প্রতি background-এর একটিই রূপ।
## Phase 5 --- Timeline & Video Rendering: সম্পন্ন (code level)

Deliverable: local মেশিনে playable MP4। বিস্তারিত: `docs/render-engine.md`।

- [x] Timeline engine (`timeline_engine/`): voice-over-ই ঘড়ি; scene = তার voice (কমপক্ষে 1.5 s); transition cut-এর মাঝখানে বসে, তাই কোনো scene-এর কথা কাটা পড়ে না; subtitle voice engine-এর মাপা সময় থেকে (তার নিজের SRT-র সঙ্গে হুবহু মেলে); music mood ও ambient sound scene থেকে; `render_hash` দিয়ে "outdated" শনাক্ত
- [x] Render package (`render_engine/package.py`): self-contained folder (`project.json`, `timeline.json`, `manifest.json` SHA-256 সহ, `scenes/`, `assets/uploads/`, `audio/narration/`, `subtitles/`, `fonts/`) ও `validate_package` (ফাইল, manifest, scene-এর ফাঁক, WAV-এর ধরন ও দৈর্ঘ্য, আপলোড করা ছবি, subtitle, ফন্ট-এর অক্ষর-আচ্ছাদন)
- [x] Renderer (`render_engine/`): Phase 4-এর SVG frame FFmpeg-এর `librsvg` দিয়ে আঁকা, camera ও parallax সহ, character-এর ওঠানামা সহ; transition `xfade` দিয়ে (fade, dissolve, slide, cut); thread-এ সমান্তরাল encode; H.264 + AAC, `+faststart`; শেষে `ffprobe` দিয়ে ফাইল পড়ে frame সংখ্যা, দৈর্ঘ্য ও মাপ মেলানো
- [x] শব্দ: narration Python-এ জোড়া; music (10 mood) ও ambient sound (জল, ঢেউ, বৃষ্টি, বাতাস, শহর, ঘর, ঝিঁঝি) FFmpeg-এর generator দিয়ে; sidechain ducking; দুই pass-এ -16 LUFS; অথবা `assets/music/`-এর নিজের ফাইল
- [x] Subtitle: ছবিতে আঁকা (ASS/libass), আলাদা track (mov_text), দুটোই, বা নেই; ফন্ট ফাইলের `cmap` পড়ে যাচাই করা হয় ফন্ট subtitle-এর প্রতিটি অক্ষর আঁকতে পারে কি না; না পারলে আপনা-আপনি আলাদা track ও সতর্কবার্তা
- [x] Quality: preview (360p, 12 fps), standard (720p, 24 fps), final (1080p, 30 fps); 16:9, 9:16, 1:1
- [x] Job (`render_jobs` table): queued, running, succeeded, failed, cancelled; অগ্রগতি, log, cancel (সেকেন্ডের কম সময়ে থামে ও অসম্পূর্ণ ফাইল মোছে), retry; restart হলে অসম্পূর্ণ job `failed`; `executor`/`external_id` Phase 6-এর জন্য রাখা
- [x] Export: `video.mp4`, `narration.wav`, `captions.srt`, `storyboard.jpg`, `project.json`, `render.log`; Range সমর্থিত download; প্রতি project-এ শেষ 5টি render রাখা
- [x] API: `docs/render-engine.md`-এর তালিকা; command line: `python -m app.render_engine.cli PACKAGE_DIR OUT_DIR`
- [x] UI: project page-এর "Video" অংশ: কী বাকি (checklist), timeline (scene, voice, subtitle, music, ambient এক সময়-অক্ষে), subtitle/music/ambient settings, quality বাছা, অগ্রগতি ও Stop, log, video player, download, storyboard sheet, render-এর ইতিহাস ও "Render again"; সাদা-কালো, emoji নেই
- [x] ছোট পরিবর্তন (আগের phase-এ): `svg.py`-তে দুটি ঐচ্ছিক parameter (`idle_seconds`, `pixel_size`; না দিলে আউটপুট আগের মতোই, test দিয়ে মেলানো); `routers/projects.py`-এ project মুছলে render ফোল্ডার মোছা ও চলমান render থামানো; `main.py`-তে router ও startup-এ অসম্পূর্ণ job বন্ধ; `audio_http.py`-তে `iter_file_range`; `config.py`/`database.py`-তে নতুন setting ও দুটি table

### Tests

| Suite | অবস্থা |
| --- | --- |
| `test_timeline` (22), `test_render_frames` (12), `test_render_fonts_captions` (8), `test_render_package` (12), `test_render_repository` (7), `test_render_audio` (11), `test_render_service` (20), `test_audio_http` (+3) = 95 নতুন test | চালানো হয়েছে, সব pass। Audio, package, service test সত্যিকারের FFmpeg, SQLite ও placeholder voice দিয়ে চলেছে: আসল MP4 তৈরি করে ffprobe-এ codec, মাপ, frame সংখ্যা, দৈর্ঘ্য, subtitle track মেলানো; cancel; ব্যর্থতা; পরিষ্কার-পরিচ্ছন্নতা; বাংলা গল্প |
| `test_render_api` (6 test) | লেখা আছে, **চালানো হয়নি**: fastapi, pydantic, httpx নেই। Router-এর কোড পাতলা stub দিয়ে সরাসরি ডাকা হয়েছে, আসল background thread ও আসল render সহ: overview, settings, start, 409 (busy ও voice নেই), polling, log, exports, ফাইল download, `Range` (206, 416), `?download`, অজানা job/ফাইল 404, retry, cancel। আসল FastAPI-র validation (`quality: "ultra"` থেকে 422, `extra="forbid"`) যাচাই হয়নি |
| পুরো backend suite | 429 test: 338 চলেছে, সব pass; 91 skip (pydantic/fastapi লাগে)। আগের phase-এর কিছু ভাঙেনি (Phase 4-এর 99 test সহ) |
| হাতে দেখা | 16:9, 9:16, 1:1 ভিডিও থেকে frame বের করে নিজে দেখা: fade-in, camera, fade-through-black transition, শেষের fade-out, subtitle। বাংলা গল্পের subtitle (যুক্তাক্ষর `স্ত`, ি-কার, ী-কার, ে-কার সহ) ছবিতে ঠিক আঁকা, FreeSans ফন্টে |
| Frontend | `npm install`/`next build` চালানো হয়নি। TypeScript `strict` mode-এ React-এর পাতলা stub দিয়ে type পরীক্ষা: নতুন ফাইলে আসল error নেই (stub-এর কারণে আসা ভুল সতর্কবার্তা বাদে, যা পুরোনো ফাইলেও একই আসে)। আসল React/Next type দিয়ে হয়নি, এবং UI কখনো browser-এ খুলে দেখা হয়নি |

নিজের মেশিনে: `cd apps/api && pip install -r requirements-dev.txt && pytest`। Skip হওয়া test-গুলো (বিশেষ করে `test_render_api`) Pydantic/FastAPI কোডের প্রথম আসল যাচাই।

### পরীক্ষায় ধরা পড়া ও ঠিক করা ভুল

- Mix-এর loudness প্রথমে FFmpeg-এর এক-pass `loudnorm` দিয়ে করেছিলাম। মেপে দেখি এটি চুপচাপ জায়গায় music ও ambient sound তুলে দিচ্ছে (loudness range বড় হলে এটি moment ধরে gain বদলায়)। বদলে দুই pass: পুরো mix মেপে একটি স্থির gain।
- ফন্ট না পাওয়া গেলে "burned" subtitle package-validation-এ ব্যর্থ হচ্ছিল, আলাদা track-এ নামার বদলে। Service test ধরেছে; এখন timeline-এ subtitle `soft` হয় ও সতর্কবার্তা আসে।
- Cancel ও ব্যর্থ job-এর render package disk-এ পড়ে থাকত; এখন সব পরিণতিতেই মোছা হয়।
- FFmpeg-এর stdout pipe বন্ধ হচ্ছিল না (ResourceWarning); বন্ধ করা হয়েছে।
- "কোনো ফন্ট আঁকতে পারে না" test-এ আমি emoji ধরেছিলাম, কিন্তু Unifont সেগুলোও আঁকে; এমন একটি noncharacter নিয়েছি যা কোনো ফন্টে নেই। `FontInfo`-র repr পুরো codepoint সেট ছাপছিল; ছোট করা হয়েছে।

### সিদ্ধান্ত

- **Remotion ব্যবহার করা হয়নি; renderer FFmpeg-ভিত্তিক।** Remotion-এর `npm install` ও headless Chromium এখানে চালানো যায় না, তাই যাচাই করা যেত না। বদলে Phase 4-এর SVG সরাসরি FFmpeg-এ আঁকা; Phase 6-এর runner-এ শুধু Python ও FFmpeg লাগবে। Package renderer-নিরপেক্ষ, পরে Remotion যোগ করা যায়।
- Renderer শুধু render package পড়ে (database বা storage নয়); এটিই Phase 6-এর runner-এ হস্তান্তরের ভিত্তি।
- Transition cut-এর মাঝখানে (overlap), তাই narration কাটে না। বিকল্প ছিল পরের scene-এর কথা শুরুর আগে transition শেষ করা, যাতে ছবি কথার আগে বদলে যায়; তা এড়ানো হয়েছে।
- Render-এর আগে Storyboard **approved** ও সব voice **ready** লাগে (Phase 4-এর সিদ্ধান্ত অনুযায়ী); Visual-এর জন্য কিছু লাগে না, কারণ তা প্রতিবার Storyboard থেকে নতুন করে নির্ধারিত।
- Quality render-প্রতি পছন্দ, project-প্রতি নয়: একই project ছোট করে যাচাই ও বড় করে চূড়ান্ত করা হয়।
- একসময়ে একটি render: একটিই সব core ব্যবহার করে।
- ফন্ট repo-তে যোগ করা হয়নি (license আপনার যাচাই করা দরকার); `assets/fonts/` আগে খোঁজা হয় এবং ফন্ট package-এ কপি হয়।
- Free API ব্যবহারের অনুমতি থাকলেও কিছু লাগেনি: সব local ও offline।

### Phase 5-এ করা হয়নি

- **Music ও ambient sound কান দিয়ে যাচাই হয়নি** (আমি শুনতে পারি না)। পরিমাপে ঠিক: দৈর্ঘ্য, stereo 48 kHz, -16 LUFS ±1.5, narration চলার সময় music প্রায় 10 dB নামে। কেমন শোনায় (pad-এর সুর, ঝিঁঝি, বৃষ্টি, volume-এর ভারসাম্য) আপনাকে শুনতে হবে। Level-এর ধ্রুবক `synth.py` ও `timeline_engine/settings.py`-তে।
- **UI browser-এ দেখা হয়নি**; timeline-এর চেহারা, video player ও polling আপনার চোখে যাচাই বাকি।
- **দীর্ঘ ভিডিও**: সবচেয়ে লম্বা পরীক্ষা 16 s-এর। 11 s-এর 1080p/30 fps ভিডিও এক core-এ 49 s লেগেছে (প্রায় 4.4 গুণ)। বেশি core-এ সমান্তরালে দ্রুত হওয়ার কথা, কিন্তু মাপা হয়নি; দীর্ঘ ভিডিওর disk ও memory ব্যবহারও মাপা হয়নি।
- **Windows ও macOS**: path এড়াতে FFmpeg-কে work folder-এ চালিয়ে শুধু relative নাম দেওয়া হয়েছে, কিন্তু এখানে শুধু Linux-এ চালানো।
- Music ফাইল WAV দিয়ে পরীক্ষা হয়েছে; আসল MP3 দিয়ে নয়।
- বাংলা subtitle শুধু FreeSans ফন্টে দেখা। Hind Siliguri বা Noto Sans Bengali-তে দেখা হয়নি।
- Character rigging, lip-sync: Phase 7। 9:16 ও 1:1 render হয় (পরীক্ষিত), কিন্তু এই দুই ratio-র জন্য আলাদা পালিশ Phase 7।
- GitHub Actions workflow, package upload, callback: Phase 6। এই phase-এ তার জন্য রাখা: `render_jobs.executor`/`external_id`, command line, package-এ ফন্ট।
- Remotion composition (উপরে দেখুন)।
- Timeline Editor (সময় হাতে টেনে বদলানো): এখন timeline শুধু দেখা যায়, সম্পাদনা করা যায় না; সময় ঠিক হয় voice-over দিয়ে।
## Phase 6 --- GitHub Automation: সম্পন্ন (code level), আসল GitHub-এ চালানো হয়নি

Deliverable: button চাপলে automated MP4 export। Setup ও বিস্তারিত: `docs/github-actions.md`।

**সবচেয়ে গুরুত্বপূর্ণ সীমা: এই code কখনো আসল GitHub-এর সঙ্গে চলেনি** (network বন্ধ)। GitHub API-র আকার নথি পড়ে লেখা; test চলেছে নিজেদের তৈরি নকল GitHub দিয়ে। প্রথম আসল run-এ অমিল ধরা পড়তে পারে (নিচে "Phase 6-এ করা হয়নি" দেখুন)।

- [x] Package upload: package validate করে zip (SHA-256 সহ) করে একটি release-এর asset হিসেবে তোলা হয় (`render_engine/github_api.py`, `archive.py`)। Workflow input-এ ফাইল যায় না আর artifact বাইরে থেকে তোলা যায় না, তাই release asset; job শেষে release ও tag মোছা হয়
- [x] Workflow (`.github/workflows/render-video.yml`): `workflow_dispatch`, input: job id, quality, release tag, asset নাম, checksum, ঐচ্ছিক callback address; `ubuntu-24.04`, `timeout-minutes: 120`, `permissions: contents: read`, job-প্রতি `concurrency`; স্টেপ: checkout (শুধু `apps/api`), Python, FFmpeg (`apt`), render, result upload (`if: always()`, `retention-days: 2`)। কোনো AI API key বা model নেই
- [x] Runner (`render_engine/github_runner.py`): package নামায়, checksum মেলায়, নিরাপদে unzip করে (`../`, absolute path, link, বেশি ফাইল বা বেশি আকার নাকচ), validate করে, Phase 5-এর renderer চালায়, `video.mp4`, `narration.wav`, `captions.srt`, `storyboard.jpg`, `render.log` ও `result.json` (সফল না ব্যর্থ ও কারণ) লেখে। **শুধু standard library লাগে**, তাই runner-এ `pip install` নেই (test দিয়ে import ধরে ধরে যাচাই করা)
- [x] Orchestration (`render_engine/github_remote.py`): package তৈরি, upload, workflow চালু, run দেখা (প্রতি 10 s), artifact নামানো, `storage/exports`-এ স্থানীয় render-এর মতো একই ফাইল বসানো, GitHub পরিষ্কার করা। অগ্রগতি workflow-র স্টেপ থেকে (checkout, Python, FFmpeg, render, upload)
- [x] Status callback: `POST /api/render-callbacks/github`, `HMAC-SHA256(secret, সময় + "." + body)`, 10 minute সময়সীমা, job id যাচাই। Callback শুধু অগ্রগতির বার (পিছোয় না) ও log বাড়ায়; **কোনো job শেষ করতে পারে না**: সফল/ব্যর্থ সবসময় GitHub-কে জিজ্ঞেস করে। ঐচ্ছিক (secret না থাকলে 404)
- [x] ব্যর্থতা ও retry: প্রতি GitHub call 3 বার (2 s, 4 s অপেক্ষা), rate limit-এ GitHub-এর বলা সময় অপেক্ষা, টানা 5 বার run দেখা ব্যর্থ হলে তবেই job ব্যর্থ, 401/403/404 সঙ্গে সঙ্গে ব্যাখ্যা-সহ ব্যর্থ; timeout-এ run বাতিল; Stop GitHub-এর run বাতিল করে (সাড়া না দিলে 90 s পরে ছাড়ে); runner-এর দেওয়া কারণ ও log job-এ; Retry একই executor-এ নতুন job। **API restart-এ GitHub-এ শুরু হয়ে যাওয়া job হারায় না**: startup-এ আবার অনুসরণ করে ফল আনে
- [x] API: render শুরুর body-তে `executor` (`local` বা `github`); `POST /api/github/check` (token repository, branch ও workflow দেখতে পায় কি না); overview-তে `github` সারাংশ; job-এ `github_run_url`
- [x] UI: "Where to make the video" (This computer / GitHub), GitHub-এর অবস্থা (কী set করা বাকি), "Check the connection", GitHub-এর ধাপের নাম, run-এর লিঙ্ক, ইতিহাসে "on GitHub"; সাদা-কালো, emoji নেই
- [x] আগের phase-এ ছোট পরিবর্তন: `config.py` (`github` setting), `render_engine/service.py` (`create_job`/`readiness`-এ `executor`: GitHub-এ local FFmpeg লাগে না; `build_package`, `export_data`, `prune_old_renders` আলাদা করা; overview-তে `github`; job-এ `github_run_url`), `render_engine/jobs.py` (GitHub-এর আলাদা pool: সে অপেক্ষা করে, CPU খায় না, তাই local render-এর পেছনে আটকায় না), `repositories/renders.py` (`executor` সহ create, `raise_progress`, `set_remote`, `interrupt_active(keep_remote)`, `remote_jobs`), `schemas/render.py`, `routers/render.py`, `main.py`, `.env.example`, `requirements-dev.txt` (PyYAML), README, `docs/render-engine.md`। **Database-এ নতুন column বা table নেই**: GitHub run-এর তথ্য `result_json`-এ

### Tests

| Suite | অবস্থা |
| --- | --- |
| `test_github_archive_callback` (13), `test_github_api` (22), `test_github_runner` (13), `test_github_remote` (45) = 93 নতুন test | চালানো হয়েছে, সব pass |
| নকল GitHub (`tests/fake_github.py`) | Localhost-এ release, asset upload, redirect, dispatch, run, job-এর স্টেপ, artifact, cancel, delete। **Dispatch করলে আসল runner program চালায়** (`python -m app.render_engine.github_runner`), তার environment আসল `render-video.yml`-এর স্টেপের `env` থেকে নেওয়া, আর output folder zip করে artifact বানায়; workflow-র input না মিললে আসল GitHub-এর মতো 422 দেয়। তাই workflow ফাইল ও code-এর নামের অমিল test-এ ধরা পড়ে |
| End-to-end | আসল render: নকল GitHub-এ আসল runner আসল package থেকে 640 x 360 ভিডিও বানিয়েছে, callback সই-সহ পৌঁছেছে (বার পিছোয়নি, কোনোটি নাকচ হয়নি), ভিডিও, WAV, SRT, storyboard ও `project.json` ঠিক জায়গায় বসেছে, release, tag ও artifact মুছেছে। Callback ছাড়াও একই ফল |
| ব্যর্থতার পথ | runner-এর কারণ, ফল ছাড়া মরা run, ভিডিও ছাড়া "সফল", GitHub "failure" বললে ফাইলে "ok" থাকলেও ব্যর্থ, upload ব্যর্থ, ভুল branch, মাঝপথে token বাতিল, কয়েকবার 503 টিকে যাওয়া ও দীর্ঘ outage-এ ব্যর্থ, release মোছা ব্যর্থ (সতর্কবার্তা, job সফল), timeout, run না দেখা, project মুছে যাওয়া |
| Cancel ও restart | চলার মাঝে Stop, শুরুর আগে Stop, সাড়া না-দেওয়া run; API "মরে" গেলে (`BaseException` দিয়ে) GitHub-এর job আবার অনুসরণ করে শেষ করা; unsent/local job বাতিল |
| Contract | workflow-র input = backend-এর পাঠানো input; স্টেপের নাম = `STEPS`; artifact ও run-name; runner-এর দরকারি variable; একমাত্র secret `STVAS_CALLBACK_SECRET`; `contents: read`; image pinned; action-এর version `@vN` |
| Token | error বার্তা, `repr` ও log-এ token আসে না (test আছে); redirect-এ token storage host-এ যায় না: guard সরিয়ে test চালিয়ে দেখেছি test ব্যর্থ হয় |
| Router (ad hoc, commit করা হয়নি) | fastapi/pydantic নেই; পাতলা stand-in দিয়ে নতুন router ও startup কোড সরাসরি চালানো হয়েছে, আসল thread pool ও নকল GitHub সহ: 23 যাচাই pass (check endpoint, callback-এর 401/404/422/accepted, GitHub render শুরু ও সফল, secret ছাড়া 409, ব্যর্থতা ও retry একই executor-এ, cancel, startup-এ restart-পরবর্তী অনুসরণ)। আসল FastAPI-র validation যাচাই হয়নি |
| পুরো backend suite | 522 test: 431 চলেছে, সব pass; 91 skip (আগের মতো, pydantic/fastapi লাগে)। Phase 1 থেকে 5-এর কিছু ভাঙেনি |
| Frontend | `npm install`/`next build` চালানো হয়নি। `tsc --strict` পাতলা React stub দিয়ে: নতুন কোডে আসল error নেই (আগের কোডেও আসা stub-জনিত 4টি ভুল সতর্কবার্তা বাদে)। আসল React/Next type দিয়ে হয়নি, UI browser-এ দেখা হয়নি |

নিজের মেশিনে: `cd apps/api && pip install -r requirements-dev.txt && pytest`। PyYAML না থাকলে workflow-পড়া test skip হয়।

### পরীক্ষায় ধরা পড়া ও ঠিক করা ভুল

- Workflow চালুর পর আমি আলাদা করে run দেখতে যেতাম। সেই এক call-এ GitHub-এর সাময়িক ত্রুটি হলে job ব্যর্থ হয়ে যেত, যদিও run চালু হয়ে গেছে। এখন dispatch-এর উত্তরেই run-এর id ও লিঙ্ক নেওয়া হয়।
- ব্যর্থতায় কিছু তোলার আগেই (যেমন project নেই) GitHub-এ tag মোছার call যেত। এখন tag তখনই ধরা হয় যখন release বানানোর চেষ্টা শুরু হয়েছে।
- Callback-এর অগ্রগতি 1.0 হলে বার 0.9000000000000001 হত (float)। সীমা আটকানো হয়েছে।
- নকল GitHub release মুছলেও তার asset রেখে দিত, যা test-এ "package মুছেছে" দাবি আড়াল করত; ঠিক করা হয়েছে। আমার দুটি test যা বলে তা করছিল না (ভুল header-এর test আসলে "damaged" ধরে; stdlib-only test আসলে import-এর ব্যর্থতায় পাস করছিল): সেগুলো ঠিক করে ইচ্ছে করে ভুল ঢুকিয়ে (mutation) যাচাই করেছি যে test ধরে।
- Workflow-তে `ubuntu-latest` ছিল; Phase 5-এর test চলেছে Ubuntu 24.04-এর FFmpeg 6.1 package-এ, তাই `ubuntu-24.04`-এ আটকানো হয়েছে।

### সিদ্ধান্ত

- **Release asset দিয়ে package পাঠানো**, কারণ GitHub-কে আপনার মেশিনে ডাকা যায় না (router-এর পেছনে) আর input-এ ফাইল যায় না।
- **GitHub-কে জিজ্ঞেস করাই সত্য; callback শুধু উপদেশ।** তাই সই চুরি গেলেও ভুয়া "সফল" বসানো যায় না। Callback ঐচ্ছিক, কারণ API-তে login নেই (docs-এ সতর্কতা)।
- Runner শুধু standard library ও Phase 5-এর renderer: `pip install` নেই, তাই পরিকল্পনার "dependency caching"-এর দরকার পড়েনি। FFmpeg প্রতি run-এ `apt` দিয়ে আসে (cache করা হয়নি, তৃতীয় পক্ষের cache action এড়াতে)।
- Artifact `retention-days: 2` ও নামানোর পরেই API তা মোছে, যাতে Free plan-এর 500 MB কোটা বাঁচে।
- GitHub job-এর আলাদা thread pool, আর নতুন database column নয় (`result_json`-এ run-এর তথ্য)।
- Environment variable-এর নাম `GITHUB_RENDER_*`, যাতে আপনার shell-এর অন্য কোনো `GITHUB_TOKEN` ভুলে ধরা না পড়ে। Callback secret repository-তে `STVAS_CALLBACK_SECRET` (GitHub `GITHUB_` দিয়ে শুরু নামের secret নেয় না)।
- GitHub-এর নিজের "re-run failed jobs" ব্যবহার করা হয়নি: রেন্ডার-ব্যর্থতা নির্ধারিত (deterministic) হলে মিনিট নষ্ট। সাময়িক ত্রুটির retry API-call স্তরে; তারপর আপনার Retry।
- Private repository সুপারিশ: public হলে render চলাকালীন package (গল্প, voice) যে কেউ নামাতে পারে।

### Phase 6-এ করা হয়নি

- **আসল GitHub-এ চালানো হয়নি।** প্রথম run-এ যা যাচাই করতে হবে: Actions-এর version (`checkout@v6`, `setup-python@v6`, `upload-artifact@v7`; আমি এগুলোর অস্তিত্ব অন্য প্রজেক্টের update থেকে দেখেছি, GitHub-এর release পাতা থেকে নয়); `workflow_dispatch`-এর `return_run_details` উত্তর (Feb 2026-এর changelog অনুযায়ী; না পেলে run-name দিয়ে খুঁজি, সেটিও আসল GitHub-এ চালানো হয়নি); `display_title` দিয়ে run মেলানো; token-এর ঠিক কোন permission লাগে (docs-এ Actions ও Contents write লিখেছি; "Check the connection" write পরীক্ষা করে না); redirect-সহ asset ও artifact download; `apt`-এর FFmpeg-এ `librsvg` (এখানে একই package-version-এ চলে, কিন্তু runner image বদলাতে পারে)।
- **কত সময় লাগে মাপা হয়নি**: কত minute একটি ভিডিওর জন্য, Free plan-এর 2,000 minute-এ কত ভিডিও। Preview দিয়ে মেপে নিন।
- **অনাথ release পরিষ্কার করার ব্যবস্থা নেই**: API ঠিক upload ও dispatch-এর মাঝখানে মারা গেলে release থেকে যায়; হাতে মুছতে হয় (docs-এ লেখা)।
- Callback সত্যিকারের network-এ (tunnel দিয়ে) চালানো হয়নি, শুধু localhost-এ।
- GitHub Enterprise Server-এ নয়। Windows/macOS runner নয়।
- Real-time চালু log (runner-এর stdout) নয়: log আসে callback-এর লাইনে ও শেষে artifact-এর `render.log`-এ।
- Multi-user বা login: নেই (পুরো প্রজেক্টেরই নেই)।
- UI browser-এ দেখা হয়নি।
## Phase 7 --- Quality & Expansion: আংশিক (code level): 9:16 ও 1:1 পালিশ, rigging, lip-sync, multi-voice

এই ধাপে আপনার চাওয়া চারটি করা হয়েছে। Plan-এর Phase 7-এর বাকি দুটি (advanced emotion model, batch rendering ও project template) **করা হয়নি**।
বিস্তারিত: `docs/voice-engine.md` (একাধিক voice), `docs/visual-engine.md` (layout, rig), `docs/render-engine.md` (lip-sync, subtitle অবস্থান)।

- [x] **Multi-voice**: character-প্রতি voice। `character_voices` table (নতুন, পুরোনো database-এ আপনা-আপনি যোগ হয়), `PUT /api/projects/{id}/voice/cast`, state-এ `cast`। Narration project-এর voice-এ; নিজের voice না থাকলে সংলাপও তাতে। Voice বদলালে শুধু সেই character-এর segment outdated হয়। Voice Studio-তে "Character voices" তালিকা; project-এর voice-এর নাম এখন "Narrator voice"
- [x] **Rigging**: `visual_engine/rig.py` ও `draw_figure(..., rig)`। কাঁধ, কনুই, কোমর, মাথার কাত, শরীর ওঠা, পলক, মুখ। Clip: দাঁড়ানো (দুলুনি), হাঁটা (জায়গায় পা-ফেলা), হাত নাড়া। Emotion শরীরে (fearful হাত বুকে ও কাঁপে, happy লাফায়, sad ঝুলে)। কথা বলার সময় মাথা নড়ে ও এক হাত অঙ্গভঙ্গি করে। খাঁটি function: যেকোনো frame আলাদা আঁকা যায়
- [x] **Lip-sync**: `voice_engine/lipsync.py`। Voice WAV-এর জোর থেকে প্রতি 1/25 s-এ মুখের আকৃতি (বন্ধ, সামান্য, মাঝারি, পুরো খোলা), package বানানোর সময় হিসাব, scene file-এ `rig.lipsync`। এক মিনিটের audio-তে 0.05 s। শুধু সংলাপ; পর্দার বাইরের কণ্ঠের মুখ নেই
- [x] **Render setting `character_motion`** (`full` ডিফল্ট / `basic` = Phase 5-এর মতো শুধু ওঠানামা) ও Render Studio-তে "Character movement"
- [x] **9:16 পালিশ**: character বড় (দুজনে 31% থেকে 38% উচ্চতা), তিনজন+ দুই সারিতে (পেছনের সারি ছোট ও উঁচুতে), প্রান্তের জন ছবির ভেতরে, prop frame-এর ভেতরে, পা উঁচুতে, subtitle নিচ থেকে 15% ওপরে ও একটু বড়
- [x] **1:1 পালিশ**: পা ও দিগন্ত উঁচুতে, subtitle নিচ থেকে 8%
- [x] **16:9 বদলায়নি**: 70টি scene-এ আগের composer-এর সঙ্গে হুবহু মিলিয়ে দেখা (একবারের যাচাই, test-এ শুধু কয়েকটি frozen মান); rig ছাড়া character-এর ছবি 450টি মিশ্রণে বাইট-সমান; subtitle-এর 16:9 মান test-এ আটকানো
- [x] আগের phase-এর ফাইলে ছোট পরিবর্তন: `database.py` (নতুন table), `repositories/cast.py` (নতুন), `voice_engine/planner.py` ও `service.py` (voice-প্রতি engine, `set_cast`, state-এ `cast`), `schemas/voice.py`, `routers/voice.py`, `visual_engine/characters.py` (ঐচ্ছিক `rig`, `_limb`-এ ঐচ্ছিক কনুই), `svg.py` (ঐচ্ছিক `rig`), `canvas.py` (9:16 ও 1:1-এর দিগন্ত ও পা), `composer.py` (9:16 layout, prop), `render_engine/frames.py`, `service.py` (lip-sync ও hash), `package.py` (`rig` যাচাই), `captions.py` (`caption_layout`), `timeline_engine/settings.py` ও `timeline.py`, `schemas/render.py`; frontend: `types/voice.ts`, `types/render.ts`, `lib/api.ts`, `voice-studio.tsx`, `render-studio.tsx`

### Tests

| Suite | অবস্থা |
| --- | --- |
| `test_voice_cast` (21), `test_lipsync` (19), `test_rig` (30), `test_render_rig` (21) নতুন; `test_voice_planner` +5, `test_render_fonts_captions` +6, `test_visual_composer` +7 (নিট) | চালানো হয়েছে, সব pass |
| `test_api_voice` +3 (cast endpoint) | লেখা আছে, **এখানে skip** (fastapi নেই)। নিচে ad hoc যাচাই দেখুন |
| পুরো backend suite | 634 test: 540 চলেছে, সব pass; 94 skip (আগের 91 + এই 3)। Phase 1 থেকে 6-এর কিছু ভাঙেনি, একটি test ছাড়া যা ইচ্ছে করে বদলানো হয়েছে (নিচে) |
| Mutation যাচাই | Voice-প্রতি engine ও planner-এর voice বাছাই ভাঙলে test ধরে; মুখের আকৃতি বন্ধ করলে `test_rig` ও `test_render_rig` দুটোই ধরে |
| Router (ad hoc, commit করা হয়নি) | পাতলা fastapi/pydantic stand-in দিয়ে cast endpoint-এর 7টি পথ: storyboard নেই 409, অচেনা character/voice/ভুল ভাষা 422, project নেই 404, সফল ও মুছে ফেলা। আসল FastAPI-র validation (যেমন অচেনা field নাকচ) যাচাই হয়নি |
| Frontend | `tsc --strict` পাতলা stub দিয়ে: আমার বদলানো কোডে আসল type error নেই (stub-জনিত `key` ও event-এর সতর্কবার্তা আগের কোডেও আছে)। `next build` ও browser-এ UI দেখা হয়নি |
| চোখে দেখা | আমি আঁকা ছবি দেখেছি: rig-এর ১২টি pose, মুখের চার আকৃতি (বড় করে), 9:16 ও 1:1-এর আগে ও পরে, 4 থেকে 6 জনের দল, এবং আসল ভিডিও থেকে তোলা frame (9:16, 1:1, 16:9) যাতে subtitle সহ Nila সংলাপ বলছে ও হাত নাড়ছে |

নিজের মেশিনে: `cd apps/api && pip install -r requirements-dev.txt && pytest`।

### পরীক্ষায় ধরা পড়া ও ঠিক করা ভুল

- 9:16-এ চারজন দাঁড় করালে বাঁ প্রান্তের জন প্রায় 15 px ছবির বাইরে যেত (আমার প্রথম layout-এ)। Test ধরেছে; এখন প্রান্তের জন যেন ভেতরে থাকে সেই সীমা আছে ও দলের spread কমানো হয়েছে।
- আমার প্রথম mutation যাচাই আসলে কিছু বদলায়নি (sed লাইনটা মেলেনি), আর `test_render_rig`-এর প্রথম সংস্করণ মুখ বন্ধ করলেও পাস করত, কারণ অঙ্গভঙ্গিতেই frame আলাদা হয়ে যায়। Test বদলে এখন নির্দিষ্ট মুখের আকৃতির চিহ্ন খোঁজে; ইচ্ছে করে মুখ বন্ধ করে দেখেছি test ব্যর্থ হয়।
- দ্রুত সংলাপে (শব্দের মাঝে 0.12 s ফাঁক) মুখ পুরো বন্ধ হয় না, শুধু সরু হয়: আমি ধরে নিয়েছিলাম বন্ধ হবে, test ভুল ছিল। এটা স্বাভাবিক কথার মতোই, তাই আচরণ রেখে test ঠিক করেছি; পুরো বন্ধ হয় 0.25 s-এর বেশি বিরতিতে।
- Phase 4-এর একটি test বলত "সরু frame-এ পাশাপাশি দুজন ওপর পড়বে না"। দুই সারির layout-এ ভিন্ন সারির জন ইচ্ছে করে ওপর পড়ে, তাই test বদলেছি: এক সারির জন ওপর পড়ে না, পেছনের সারি ছোট ও উঁচুতে।
- Rig-এর প্রথম হাঁটায় দুই পা একই দিকে হেলত (সামনে থেকে দেখা হাঁটা নয়, দুলুনি লাগত)। ছবি দেখে ধরেছি; এখন এক পা বাইরে এসে ফেরে, তারপর অন্যটি।

### সিদ্ধান্ত

- **Lip-sync জোর মেনে চলে, ধ্বনি নয়।** ধ্বনি থেকে মুখের আকৃতি পেতে model লাগে আর বাংলার জন্য যাচাই করা কিছু আমার হাতে নেই। একটি সস্তা বর্ণালি-অনুমান ("ও" বনাম "আ") যোগ করিনি, কারণ আসল কথায় যাচাই না করে তা এলোমেলো দেখাত।
- **Lip-sync package-এ, renderer-এ নয়**: runner শুধু standard library চালায়; আর একই package একই ভিডিও দেয়।
- **Rig ঐচ্ছিক parameter**, বিদ্যমান `draw_figure` ভাঙিনি; rig-এর কোণের দিক ও আগের fixed pose-এর কোণ test দিয়ে মেলানো (stand, walk, raised হুবহু একই আঁকা হয়)।
- **`character_motion` ডিফল্ট `full`।** আগের project-এর শেষ ভিডিও তাই "outdated" দেখাবে; তা ঠিক, কারণ নতুন render-এ ছবি আলাদা।
- **9:16-এ দুই সারি**, একটানা এক সারি নয়: তিনজন+ এক সারিতে রাখলে ফোনের সরু ছবিতে সবাই খুব ছোট হত।
- Character-এর voice project-এর ভাষার সঙ্গে মিলতে হবে (আগের নিয়ম একই)।

### Phase 7-এ করা হয়নি

- **Advanced emotion model, batch rendering, project template** (plan-এর Phase 7-এর বাকি তিনটি)।
- **আপনার ElevenLabs key ব্যবহার করা হয়নি।** এটি নতুন একটি TTS adapter হত (network লাগে, আর ঠিক কোন model বাংলা বলে তা যাচাই করতে হত)। চাইলে পরের ধাপে করা যায়; Multi-voice-এর কাঠামো তার জন্য তৈরি (voice registry-তে নতুন `engine`)।
- **আসল voice-এ lip-sync ও multi-voice চালানো হয়নি।** Test চলেছে placeholder voice ও বানানো সুর (tone) দিয়ে। আসল বাংলা কথায় মুখ কেমন লাগে, আর দুটি আসল voice কতটা আলাদা শোনায়, তা আপনার চোখ-কান দিয়ে দেখতে হবে। Mouth-এর ধ্রুবক (`voice_engine/lipsync.py`-এর `OPEN_RANGE_DB`, `RELEASE`, `*_BELOW`) সেখানেই বদলানো যায়।
- **Visual Studio-র still ও CSS preview-তে rig নেই**; নড়াচড়া শুধু ভিডিওতে। দেখতে "preview" মানে ছোট ভিডিও render করুন।
- হাঁটু নেই; হাঁটা জায়গায় পা-ফেলা (character এক জায়গা থেকে অন্য জায়গায় যায় না); ঠোঁটের "ও/ই" আকৃতি নেই; পাশ ফেরা মুখ নেই (সবসময় সামনে-মুখ)।
- আপলোড করা ছবির character-এ rig বা মুখ নেই।
- 1:1 ও 9:16 পালিশ আমার চোখের বিচারে; ফোনে বা সামাজিক মাধ্যমের app-এ দেখা হয়নি, তাই "নিচের 15% ঢাকা" ধারণাটি সাধারণ জ্ঞান, মাপা নয়।
- UI browser-এ দেখা হয়নি। GitHub-এ আসল run এখনো বাকি (Phase 6-এর সীমা)।

## Phase 8 --- Phase 7-এর বাকি তিনটি: Advanced emotion model, Batch rendering, Project template: সম্পন্ন (code level), আসল ElevenLabs-এ চালানো হয়নি

Deliverable: Phase 7-এর বাকি কাজ (plan-এর "Advanced emotion model integration", "Batch rendering ও project templates")।

### Emotion

- [x] **Emotion model** project-প্রতি: `basic` (ডিফল্ট, আগের আচরণ হুবহু) ও `contextual` (যতিচিহ্ন, আগের line-এর emotion, গল্পের শেষ দেখে সামান্য বদল); `voice_engine/emotion_model.py`। হাতে দেওয়া মান সবসময় জেতে
- [x] **যে voice নিজে emotion অভিনয় করে** (`native_emotion`): emotion ও intensity-র নির্দেশ (`Direction`) পায়; তার ওপর speed/pitch/loudness আবার বাঁকানো হয় না
- [x] **ElevenLabs adapter** (`tts/elevenlabs.py`): `eleven_v3`-এ emotion audio tag, অন্য model-এ `voice_settings`; 24 kHz PCM থেকে WAV; retry, 401/quota/429/5xx-র আলাদা আচরণ; কেনা audio-র disk cache
- [x] **Credit ledger** (`tts/usage.py`, table `tts_usage`): পাঠানোর আগে খরচ ধরা, ব্যর্থ হলে ফেরত, সীমা পেরোলে request যায় না; `character-cost` header থাকলে প্রকৃত খরচ; পঞ্জিকা-মাস বা `ELEVENLABS_RESET_DAY`
- [x] পাঠানোর আগে **সর্বোচ্চ খরচের হিসাব** (`GET /api/projects/{id}/voice/credits`), গণনা শুধরানো (`PUT /api/voice/credits`)
- [x] Voice Studio: "Emotion" অংশ (model বাছা, credit দেখা, গণনা শুধরানো); ElevenLabs voice-এ "নিজেই emotion অভিনয় করে" বার্তা

### Batch rendering

- [x] `POST/GET /api/render-batches`, `GET .../{id}`, `.../cancel`, `.../retry`; ৫০টি project পর্যন্ত
- [x] এক-এক করে, ক্রমানুসারে; item-এর render job পালা এলে তৈরি (project-এর তখনকার অবস্থায়); হাতে শুরু করা render একই সারিতে
- [x] তৈরি নয় এমন project `skipped` কারণ সহ; কোনোটিই না হলে 409; একটি ব্যর্থ হলে বাকিরা চলে
- [x] Batch-এর status সংরক্ষিত নয়, item থেকে হিসাব; restart-এর পর শুরু না-হওয়া item `cancelled`, job-ওয়ালা item তার job অনুসরণ করে
- [x] UI: `/batches` (বাছা, quality, কোথায় render, সাম্প্রতিক তালিকা), `/batches/{id}` (প্রতি item-এর অবস্থা, অগ্রগতি, Download MP4, Stop, "Render the rest again")

### Project template

- [x] পাঁচটি built-in (Widescreen, Expressive, Vertical short, Square post, Quiet narration) ও project থেকে সংরক্ষণ; `POST/GET/PUT/DELETE /api/templates`, `POST /api/templates/{id}/projects`
- [x] Template-এ থাকে ভাষা, আকার, target দৈর্ঘ্য, voice, render settings, emotion model: গল্প, character, cast নয়। ব্যবহারে সংযোগ থাকে না
- [x] প্রয়োগ করা যায়নি এমন জিনিসের জন্য `notes` (voice নেই বা ভিন্ন ভাষার, music file নেই)
- [x] UI: নতুন project পাতায় "Start from a template" (মোছা সহ); project পাতার শেষে "Save as template"

### Tests

Phase 7-এর শেষে 634 test (540 চলেছে, 94 skip)। এখন **811 test: 701টি চলেছে, সব pass; 110টি skip**।

| Suite | অবস্থা |
| --- | --- |
| `test_usage_ledger` (13), `test_elevenlabs` (42), `test_emotion_model` (33), `test_voice_emotion_service` (21) | চালানো হয়েছে, সব pass। ElevenLabs-এর test চলে localhost-এর একটি নকল server-এ (`tests/fake_elevenlabs.py`) |
| `test_render_batch` (27, তার মধ্যে দুটি project আসলে FFmpeg-এ render), `test_project_templates` (25) | চালানো হয়েছে, সব pass |
| `test_api_phase8` (16) | লেখা আছে, **চালানো হয়নি**: এই পরিবেশে fastapi, pydantic, httpx নেই (আগের API test-এর মতোই skip) |
| Phase 1 থেকে 7-এর বাকি সব | আগের মতো pass |
| Frontend | `tsc` চালিয়েছি react/next-এর ছোট বানানো ঘোষণা (shim) দিয়ে: নতুন ও বদলানো ফাইলে type error নেই; ইচ্ছে করে দুটি ভুল বসিয়ে দেখেছি তা ধরা পড়ে। `npm install`, `next build` ও browser-এ দেখা **হয়নি** |
| Router ও schema ফাইল (`routers/batches.py`, `templates.py`, `schemas/batch.py`, `template.py`, voice-এর নতুন অংশ) | import করা যায়নি (fastapi নেই); তাই শুধু syntax, আমদানি-করা নাম ও অসংজ্ঞায়িত নাম static ভাবে যাচাই। **আসল চালানো বাকি** |

Mutation যাচাই (ইচ্ছে করে কোড ভেঙে দেখা test ধরে কিনা): credit সীমা উপেক্ষা, cache পড়া বন্ধ, ব্যর্থতায় ফেরত না দেওয়া, native voice আবার বাঁকানো, তৈরি-নয় project queue-তে ঢোকানো, item-এর মাঝে Stop উপেক্ষা, ব্যস্ত project-এর জন্য অপেক্ষা না করা, template-এর voice-ভাষা না মেলানো, নামের বড়-ছোট হাতের অক্ষরে পার্থক্য ধরা, emotion model প্রয়োগ না করা: প্রতিটি ক্ষেত্রে অন্তত একটি test ব্যর্থ হয়েছে।

### পরীক্ষায় ধরা পড়া ও ঠিক করা ভুল

- Emotion model বদলালে scene-এর track আবার mix হচ্ছিল না। শুধু বিরতি বদলালে audio outdated হয় না, তাই scene-এর দৈর্ঘ্য পুরোনোই থেকে যেত। `test_contextual_pauses_reach_the_scene_without_redoing_audio` ধরেছে; এখন model বদলালে তৈরি scene আবার mix হয় (হাতে বিরতি দেওয়ার মতোই)।
- `...`-এর test-এ আমি ধরেছিলাম বিরতি preset-এর পূর্ণ মানের ওপর +0.25। আসলে intensity কমলে preset-এর নিজের বিরতিও কমে; আচরণ ঠিক, test ভুল ছিল।
- Batch test-এর সহায়ক function `draft` অবস্থার project-এ voice বানাতে চাইত (তা শুধু অনুমোদিত storyboard-এ চলে); আর Stop-এর test-এ আমার নকল worker driver-এর আগেই job শেষ করে দিচ্ছিল। দুটোই test-এর ভুল, code-এর নয়।
- নকল ElevenLabs server বন্ধ হতে প্রতি test-এ আধ সেকেন্ড লাগত (মোট ২১ s)। Poll-এর বিরতি কমিয়ে 0.8 s।

### সিদ্ধান্ত

- **`basic` ডিফল্ট, `contextual` ঐচ্ছিক।** আমি `contextual`-এর সংখ্যা কানে যাচাই করিনি; ডিফল্ট বদলালে আপনার তৈরি সব audio-র শব্দ বদলাত।
- **Database-এ শুধু নতুন table** (`voice_settings`, `tts_usage`, `render_batches`, `render_batch_items`, `project_templates`), কোনো column বদলায়নি: পুরোনো database `init_db`-এ নিজে নতুন table পায়।
- **Audio hash-এ নির্দেশ ঢোকে শুধু native voice-এ।** অন্য সব voice-এর hash আগের মতোই, তাই আপনার তৈরি audio outdated হয়নি।
- **Batch এক-এক করে**, একসঙ্গে নয়: local render আগে থেকেই সব core নেয়; GitHub-এ একসঙ্গে পাঠালে বিনামূল্যের minutes ফুরোয়।
- **Credit হিসাব রক্ষণশীল ও পাঠানোর আগে ধরা।** Service-এর সঙ্গে না-মেলা হলে গণনা শুধরানোর পথ আছে। Flash/Turbo model-এ অর্ধেক হার আমি pricing পাতা থেকে ধরেছি; প্রকৃত খরচের header (`character-cost`) এলে সেটাই জেতে।
- **Bengali-র জন্য ডিফল্ট `eleven_v3`**: ElevenLabs-এর নথিতে তার ভাষা-তালিকায় Bengali আছে।
- **Template ও project-এর মধ্যে সংযোগ নেই**; template-এ cast রাখা হয়নি কারণ character গল্পের নিজস্ব।
- **Template ব্যবহার একটি সার্ভার-ডাক** (`.../projects`), কারণ render settings ও emotion model server-এ প্রয়োগ হতে হয়।
- Plan-এর rule 2 (সব inference local) ও ElevenLabs: আপনি বিনামূল্যের বাইরের API-র অনুমতি দিয়েছেন; এটি ঐচ্ছিক, key না দিলে কিছু বদলায় না।

### Phase 8-এ করা হয়নি / আপনার যাচাই বাকি

- **আসল ElevenLabs-এ চালানো হয়নি** (এই পরিবেশে network নেই)। Endpoint, header ও body নথি থেকে লেখা; প্রথম চালানোয় এমন কিছু আলাদা হতে পারে যা নকল server ধরেনি। `character-cost` header ও `v3`-এ `stability` শুধু 0.0/0.5/1.0 নেয়, এই দুটি আমার স্মৃতি থেকে, নথিতে দেখিনি।
- **Audio tag-এর কানে যাচাই হয়নি।** `[sad]`, `[angry]`, `[happily]` ElevenLabs-এর নথিতে আছে; বাকি ছয়টি (`scared`, `surprised`, `nervous`, `calmly`, `hopeful`, `determined`) আমার অনুমান। বাংলা সংলাপে tag কতটা কাজ করে তা আপনাকে শুনে দেখতে হবে।
- **Eleven v4:** ElevenLabs-এর নথিতে নতুন model-এর সুপারিশ আছে; তার model id ও settings আমি যাচাই করিনি।
- **10,000 credit মানে 10,000 শব্দ নয়, প্রায় 10,000 অক্ষর** (আনুমানিক ১০ মিনিটের কথা)। বাংলায় মাসে হাজার-দুয়েক শব্দ। তাই সব narration ElevenLabs-এ না দিয়ে মূল সংলাপে দেওয়ার পরামর্শ (`docs/voice-engine.md`)।
- **Free plan-এ commercial license নেই**; প্রকাশের আগে শর্ত দেখুন। Free plan-এ API দিয়ে Voice Library-র voice চলে কিনা আমি নিশ্চিত নই।
- Emotion model **বিধির তালিকা**, শেখানো model নয়: গল্প বোঝে না।
- Batch: সব video একসঙ্গে zip নামানো নেই; একই project দুই quality-তে এক batch-এ দেওয়া যায় না; একসঙ্গে একাধিক render নেই।
- Template: cast ও গল্পের শুরুর text রাখা যায় না; UI-তে নাম বদলানো নেই (API-তে আছে); template অন্য মেশিনে আনা-নেওয়া নেই।
- UI browser-এ দেখা হয়নি; HTTP-স্তরের test (`test_api_phase8`) চালানো হয়নি। GitHub-এ আসল run এখনো বাকি (Phase 6-এর সীমা)।


---

## Phase 9 — Stabilize (২০২৬-১১-৩০)

আপডেট প্ল্যান v2.3-এর Phase 9 (9.1 থেকে 9.9)। পরিকল্পনা এখন `docs/update-plan-v2.md`-এ। নিয়ম মানা হয়েছে: বিদ্যমান কাঠামোয় কাজ, কাজ-করা module নতুন করে লেখা নয়, শুধু Phase 9-এর কাজ (বিদ্যমান test শুধু তখনই বদলেছে যখন API-র চুক্তি বদলেছে)।

### সারাংশ: কী চালানো হয়েছে, কী হয়নি

| ধাপ | অবস্থা | প্রমাণ |
| --- | --- | --- |
| 9.1 Async analyze job (504 শেষ) | **সম্পন্ন ও যাচাইকৃত** | আসল uvicorn-এ `POST analyze-story` 3.8 ms-এ `202`; ধীর (stream করা) নকল Ollama দিয়ে অগ্রগতি, Stop (0.75 s-এ থামে), reload করে চলমান job ফিরে পাওয়া: সবই ফোনের মাপের আসল browser-এ দেখা |
| 9.2 পুনরুৎপাদনযোগ্য পরিবেশ, System check | **কোড সম্পন্ন; আসল Codespace-এ চালানো বাকি** | `scripts/setup.sh` পরিষ্কার copy-তে Codespace-নকল করে চলেছে (দুবার, idempotent); `doctor`, `GET /api/system-check`, UI বার test ও browser-এ দেখা। `.devcontainer` JSON বৈধ, কিন্তু আসল Codespace-এ কখনো খোলা হয়নি |
| 9.3 বাংলা ফন্ট | **সম্পন্ন ও যাচাইকৃত** | Hind Siliguri (OFL) repo-তে; যুক্তাক্ষর সহ ছবিতে আঁকা (libass ও Chrome দুটোতেই চোখে দেখা); test + checksum-সহ license register |
| 9.4 Input cleaner | **সম্পন্ন** | `story_engine/clean.py`, 19 test; শিরোনাম আলাদা, `*`/`**`/`###` সরে, শব্দ ও `—` সংলাপ অক্ষত |
| 9.5 Approve gate | **কাঠামো সম্পন্ন; Phase 10-এর validator এখনো নেই** | `storyboard-check`, শর্তসহ approve (`409` ও কারণ), UI-তে "Approve anyway" নিশ্চিতকরণসহ; শুধু বিদ্যমান `bible_problems`/`scene_problems` যুক্ত। পুনরাবৃত্তি/ভাঙা শব্দ/coverage ধরবে Phase 10.6 |
| 9.6 CI | **ফাইল সম্পন্ন; GitHub-এ চালানো বাকি** | `ci.yml` (api, web, video job); skip হলে লাল; এখানে একই কমান্ড হাতে চালিয়ে পাস |
| 9.7 Config ও model সতর্কতা | **সম্পন্ন** | `.env.example` নোট; `model_hint` (নামের আকার থেকে অনুমান); UI সূচক ও System check |
| 9.8 Remotion spike | **চালানো ও মাপা হয়েছে (এই sandbox-এ); GitHub runner-এ বাকি** | নিচে |
| 9.9 Local TTS bake-off | **প্রস্তুতি সম্পন্ন; মাপা হয়নি** | নিচে: কোনো আসল voice নামানো যায়নি |

### Tests

| | আগে (Phase 8) | এখন |
| --- | --- | --- |
| Backend (`pytest`) | 811-এর মধ্যে 810 pass, **1 fail**; ~110 test আগে কখনো চলেনি (fastapi ছিল না) | **916 pass, 0 fail, 0 skip** (222 s, 1 core) |
| Web `tsc --noEmit` | কখনো আসল React/Next type দিয়ে চলেনি | পাস |
| Web `next build` | কখনো চলেনি | পাস (এই sandbox-এ Google Fonts মক করে, কারণ এখানে fonts.googleapis.com বন্ধ; আসল পরিবেশে মক লাগে না) |
| Remotion `tsc` | নতুন | পাস |

Phase 9-এ test সংখ্যা নেট +105 (811 থেকে 916); ছয়টি নতুন test ফাইল। যে test-গুলো বদলেছে তার কারণ একটাই: analyze এখন `202` + job ফেরত দেয়, তাই পুরোনো test-গুলো `tests/api_helpers.py`-এর `analyze()` দিয়ে job শেষ হওয়া পর্যন্ত অপেক্ষা করে।

**Mutation যাচাই:** ইচ্ছে করে কোড ভেঙে দেখেছি test ধরে কি না। দুটির একটি (শেষ মুহূর্তের Stop) প্রথমে **ধরা পড়েনি**: কোনো test সেই পথে পৌঁছাত না। সেটির জন্য নির্দিষ্ট test যোগ করে আবার ভেঙে দেখেছি: এবার ধরা পড়ে।

### প্রথম আসল চালনায় ধরা পড়া ভুল (প্ল্যানে আশা করা হয়েছিল)

1. **Render/batch Stop-এ দুটি race (আগে ~তিনবারে একবার fail):**
   - `RenderService.cancel()` job-কে "queued" পড়ে, ঠিক তখন worker সেটিকে "running" করে ফেলে, তারপর cancel শর্তহীনভাবে "cancelled" লিখে দিত। ফলে job বাতিল দেখাত অথচ render চলতে থাকত। এখন SQL-এ `WHERE status='queued'` (`cancel_queued`), আর worker `mark_running` ব্যর্থ হলে render শুরুই করে না। cancel-এর পর ফাইল **আগে** মুছে তারপর "cancelled" লেখা হয়।
   - Batch driver Stop-এর ঠিক আগে item-কে পড়ে ফেললে বাতিল-হওয়া item আবার "running" হয়ে যেত। এখন `start_item` শুধু `queued` থেকে `running` করে।
   - ফল: ব্যর্থ test এখন 25 বারের 25 বার পাস; প্রতিটির জন্য নির্দিষ্ট regression test আছে।
2. **অগ্রগতি-বার ১৪%-এ আটকে যেত:** তিন attempt-এর বার সমান ভাগ করা ছিল, তাই প্রথম attempt-এ সফল হলে বার প্রায় শুরুতেই থেকে হঠাৎ 100%। এখন প্রথম attempt বারের 70% পায়।
3. **দুবার একই সমস্যা:** পুরোনো "model left these problems unfixed" বাক্স আর নতুন gate-বাক্স একই সমস্যা দুবার দেখাত; gate থাকলে পুরোনোটা লুকানো।
4. আমার নিজের test-script-এ দুটি ভুল (beep-এর মাত্রা ধরে নেওয়া; button render হওয়ার আগে চাপা): প্রোডাক্টের ত্রুটি নয়, কিন্তু spike-এর measure-স্ক্রিপ্ট এখন আপেক্ষিক শনাক্তকরণ ব্যবহার করে।

### 9.1: যা বদলেছে (আচরণ)

- `POST /projects/{id}/analyze-story` → `202 {job_id, job}`। চলমান job থাকলে দ্বিতীয় ট্যাপে সেই job-ই ফেরে (দ্বিতীয় job হয় না)।
- `GET /generation-jobs/{id}`: `status` (queued/running/succeeded/failed/cancelled), `stage` (reading, cleaning, asking_model, checking, saving), `progress`, `message`, `error`, `warnings`।
- `POST /generation-jobs/{id}/cancel`; `GET /projects/{id}/generation-jobs` (reload করলে চলমান job ফিরে পাওয়া)।
- Ollama call এখন `stream: true`: **`OLLAMA_TIMEOUT_SECONDS` মানে এখন "Ollama সর্বোচ্চ কতক্ষণ চুপ থাকতে পারে"** (model লোড বা দুই টুকরোর মাঝে); পুরো উত্তরের সীমা নতুন `OLLAMA_TOTAL_TIMEOUT_SECONDS` (ডিফল্ট 900)। চুপ থাকলে এখন "Ollama সাড়া দিচ্ছে না/model লোড হচ্ছে" ধরনের আলাদা বার্তা (আগে সবই "Cannot reach")। Stop চাপলে stream-এর মাঝেই call বন্ধ হয়।
- প্রতিটি ব্যর্থতার বার্তায় কারণ ও করণীয় (যেমন `ollama pull <model>`, `ollama serve`, System check খোলা); কখনো শুধু "status 504" নয়: gateway-ত্রুটির (502/503/504) বার্তাও এখন কারণ ও করণীয় বলে।
- Database: `generation_jobs`-এ পাঁচটি নতুন column (`stage`, `progress`, `message`, `cancel_requested`, `warnings_json`)। **পুরোনো database নিজে migrate হয়** (`init_db` ঘাটতি column যোগ করে; test আছে)। API restart হলে চলমান job "failed: API restarted" হয়।
- কাজ চলার সময় গল্প edit হলে পুরোনো গল্পের storyboard নতুন লেখায় বসানো হয় না (job ব্যর্থ, কারণসহ)।
- গল্পের শুরুর `###` শিরোনাম এখন storyboard-এর title হয় (মডেলের অনুমান নয়) এবং narration-এ ঢোকে না।
- **অনুবাদের নোট:** UI-র ভাষা এখনো ইংরেজি, তাই ত্রুটির বার্তাও ইংরেজিতে (প্ল্যানের বাংলা বার্তাগুলো কী বোঝাতে হবে তার বিবরণ ধরেছি)।

### 9.2 ও System check

- `GET /api/system-check` (আর `scripts/doctor.py`, একই কোড `app/system_check.py`): Python package, FFmpeg ও তার প্রয়োজনীয় encoder/decoder/filter (libx264, aac, librsvg, ass, xfade, sidechaincompress, loudnorm...), বাংলা ফন্ট coverage, Ollama ও model, voice, storage লেখা যায় কি না ও disk, GitHub (ঐচ্ছিক), `.env`। প্রতিটির `ok`/`warn`/`fail`, কী পাওয়া গেছে ও করণীয়। কোনো check নিজে ভাঙলে সেটি `fail` হিসেবে আসে, বাকিগুলো চলে।
- `doctor` Python package install হওয়ার **আগেও** চলে (এবং বলে যে package নেই)।
- UI: পাতার ওপরে System check বার: সব ঠিক থাকলে এক লাইন, সমস্যা থাকলে নিজে খুলে কারণ ও "What to do"।
- **যা যাচাই করিনি:** আসল GitHub Codespace-এ `devcontainer.json` ও apt-ভিত্তিক FFmpeg install (এখানে FFmpeg আগে থেকেই ছিল); `INSTALL_OLLAMA=1` (ollama.com এখানে বন্ধ)। setup.sh-এর বাকি সব (pip, `npm ci`, `.env` ও Codespace-URL বসানো, দ্বিতীয়বার চালানো) পরিষ্কার copy-তে চলেছে।

### 9.5 Approve gate: সীমা

Gate এখন শুধু যা আগে থেকে ছিল তাই ধরে (`bible_problems`, `scene_problems`: চরিত্রের চেহারা অসম্পূর্ণ, সংলাপের বক্তা `characters_present`-এ নেই)। **স্ক্রিনশটের সমস্যা (একই বাক্য বার বার, ভাঙা শব্দ, গল্প বদলে যাওয়া) এখনো gate ধরে না**: সেগুলো Phase 10.6-এর validator। সেগুলো `story_engine/gate.py`-এর `VALIDATORS` তালিকায় যোগ করলেই gate-এ আসবে, UI বদলাতে হবে না। Phase 11 একইভাবে `unresolved` ছবি যোগ করবে।

### 9.8 Remotion spike: ফল

**পরীক্ষা:** `apps/video/` (4.0.547): 1080x1920, 30 fps, দুটি দৃশ্য (দিন/রাত, SVG), একটি SVG চরিত্র (হেঁটে ঢোকে, দোলে, পলক, হাত, কথার সময় ঠোঁট), বাংলা caption (Hind Siliguri), narration + ducked music, fade/slide transition। সিঙ্ক মাপতে 2.000 s-এ ছবি সাদা ঝলকায় ও narration-এ beep।

**কোথায় চলেছে:** এই sandbox-এ: **1 CPU core, ~8 GB RAM**, Chromium 158 (npm-এর `@sparticuz/chromium` প্যাকেজ থেকে; Remotion-এর নিজস্ব Chrome Headless Shell নয়)। **GitHub runner-এ চালানো হয়নি।**

| মাপ | ফল |
| --- | --- |
| ফরম্যাট | 1080x1920, 30 fps, H.264 + AAC |
| ১০.৫ s ভিডিও | 44 s (4.14 s প্রতি ভিডিও-সেকেন্ডে) |
| **৬০.৫ s ভিডিও** | **227 s (3.8 মিনিট), 3.76 s প্রতি ভিডিও-সেকেন্ডে**, ফাইল 16 MB |
| সর্বোচ্চ memory | **~1.7 GB** (Chrome-এর সব process মিলিয়ে) |
| শব্দ-ছবি সিঙ্ক | beep ও ঝলকের ফারাক **0.1 ms** (এক frame = 33 ms) |
| বাংলা আঁকা | চোখে দেখা: `স্ত ক্ষ দ্ব ন্ত`, ি/ী/ো-কার, `ছাত্রছাত্রীরা`, বাংলা সংখ্যা `২টা`, ইংরেজি মিশিয়ে: সব ঠিক গঠিত (`docs/images/remotion-spike-*.png`) |
| Transition | fade চোখে দেখা (দিন → রাত); slide কোড আছে, ছবি দেখিনি |

**প্ল্যানের পাস-শর্তের সঙ্গে:** বাংলা ঠিক আঁকা: পাস; audio-frame সিঙ্ক: পাস; ১ মিনিটের ভিডিও ~30 মিনিটের মধ্যে, memory-তে ব্যর্থ না হয়ে: পাস (3.8 মিনিট, 1.7 GB)।

**এই ফল যা প্রমাণ করে না (গুরুত্বপূর্ণ):**
- দৃশ্য এখানে খুব সরল (দুটি ব্যাকগ্রাউন্ড, একটি চরিত্র)। আসল Golden Story-তে ১৪+ দৃশ্য, বেশি prop, ভিড়, একাধিক চরিত্র; Phase 13-এ আবার মাপতে হবে। সরল দৃশ্যের গতি আসল গতির সীমা নয়।
- GitHub runner-এর CPU ও memory আলাদা: workflow (`remotion-spike.yml`, হাতে চালানো) সেখানে একই মাপ নেবে। **সিদ্ধান্ত নেওয়ার আগে ওটি একবার চালান।**
- Music ducking-এর কোড আছে (narration-এর সময় 0.12, বাইরে 0.40, 0.3 s ramp); মাত্রা মাপিনি, শুনিওনি।
- Audio-র আসল গুণ (কণ্ঠ, music) শোনা যায়নি; narration একটি test tone।

**আমার সুপারিশ:** যা মাপা গেছে তাতে Remotion ব্যর্থ হওয়ার কোনো লক্ষণ নেই এবং আপনার "ভালো হলে Remotion" শর্ত পূরণের পথে। GitHub-এ spike চালিয়ে সংখ্যা মিললে Phase 11-এর asset React SVG component হিসেবে বানানো নিরাপদ। সিদ্ধান্ত আপনার।

**License:** Remotion-এর Free License ব্যক্তি ও ≤3 জনের for-profit সংস্থার জন্য (আগে যাচাই করা); 5.0-এ আপগ্রেডের আগে আবার পড়তে হবে।

### 9.9 Local TTS bake-off: প্রস্তুতি, ফল নেই

- **কেন মাপা হয়নি:** এই sandbox-এ Hugging Face বন্ধ, তাই Piper-এর কোনো voice file নামানো যায়নি; `models/voices.json` আগের মতোই খালি। **কোনো আসল voice-এর গতি/memory/মান এখনো জানা নেই।**
- যা প্রস্তুত: `tools/benchmark_tts.py --set golden` (ছয়টি লাইন: প্রশ্ন, সংলাপ, প্রশ্নের সারি, বাংলা সংখ্যা `২টা`, বাংলার ভেতরে ইংরেজি, লম্বা narration), রিপোর্টে এখন voice-এর disk size ও process-এর সর্বোচ্চ memory আছে (placeholder voice-এ test পাস)। `docs/voice-bakeoff.md` ধাপে ধাপে বলে কী চালাবেন।
- লাইনগুলো পরিকল্পনা থেকে নেওয়া নমুনা, গল্পের হুবহু লেখা নয় (ফাইলে লেখা আছে)।
- **Indic Parler-TTS ও IndicF5-এর adapter নেই** (Phase 12-এর কাজ): আগে Piper ও MMS-এর ফল দেখে ঠিক হবে সেগুলো দরকার কি না। MMS-এর license CC-BY-NC, শুধু অবাণিজ্যিক পরীক্ষায়।
- Piper voice-এর Hugging Face ঠিকানা Piper-এর সাধারণ নিয়ম অনুযায়ী লেখা, **যাচাই করা যায়নি**: 404 এলে doc-এ দেওয়া ট্রি-লিংক দেখুন।

### Golden scorecard

**এই phase-এ চালানো যায়নি**, এবং সেটি সততার সঙ্গে লিখছি (নিয়ম 18): Golden Story-র scorecard (coverage, scene সংখ্যা, বক্তা, ছবি-মিল) Phase 10-এর story engine ও `tools.eval_story`-র ওপর নির্ভর করে; Phase 9 সেই অংশ বদলায়নি। G1-G5 fixture (প্ল্যানে Phase 9 থেকে শুরু বলা) তৈরি হয়নি: G1, G2 আমার লেখার কথা, G2-র তথ্য আপনার যাচাই করার; G3 হুবহু গল্পের লেখা ছাড়া শুধু সারাংশ থেকে বানাতে চাইনি (আপনার গল্পে আমার বানানো লাইন বসানো উচিত নয়)। Phase 10-এর শুরুতে এগুলো হবে।

### সিদ্ধান্ত ও সতর্কতা

- বাংলা ফন্ট হিসেবে **Hind Siliguri Regular** (OFL; Google Fonts repo থেকে, 2026-11-30)। license ও checksum `assets/LICENSES.md`-এ; test ফাইল বদলালে বা ফন্ট ফাইল লিস্ট ছাড়া যোগ হলে ফেল করে।
- `.devcontainer`-এ Node `lts`, Python 3.12 (bookworm image)। README আগে Python 3.10+ বলত; **শুধু 3.12-এ test করেছি**।
- Ollama ডিফল্ট ইনস্টলে নেই: `INSTALL_OLLAMA=1 bash scripts/setup.sh` (যাচাইহীন)। System check Ollama না পেলে এখন লাল দেখায়: Groq (Phase 10.8) এলে এই শর্ত "Ollama অথবা cloud provider" হবে।
- অগ্রগতি-বারের আকার অনুমান: মডেল কত অক্ষর লিখবে তার একটি আন্দাজ (6,000) ধরে বার চলে। ছোট গল্পে বার শেষের আগে 100%-এ লাফাতে পারে। Phase 10-এ call-গুলো ছোট ছোট হয়ে গেলে এটি বদলাবে; আসল model-এর আসল মান দেখে ঠিক করা হবে।
- `model_hint` নামের আকার থেকে অনুমান (7B-র নিচে "শুধু ছোট ইংরেজি ট্যাগ", 7B বা বেশি "চেষ্টা করার মতো, মাপা হয়নি")। এটি মাপা মান নয়; Phase 10 Golden Story দিয়ে মাপলে বদলাবে।
- Browser যাচাই হয়েছে headless Chromium-এ, 390x844 ফোনের মাপে, `next dev` মোডে; আসল ফোনে নয়। 0টি console/page error। UI-র পুরো Playwright smoke (Phase 15) এখনো নেই।
- `apps/web/package-lock.json` ও `apps/video/package-lock.json` নতুন (CI-র `npm ci`-র জন্য); `apps/video/node_modules` ইত্যাদি zip-এ নেই।

### আপনার করণীয়

1. নতুন Codespace খুলে `docs/codespaces.md` অনুসরণ করুন; System check সবুজ হলে ভালো, লাল হলে বার্তার "What to do"। **Port 8000 Public করুন** (নইলে পাতা "API offline" দেখাবে)।
2. GitHub → Actions → **CI** ও **Remotion spike** চালান; spike-এর summary ও artifact (ভিডিও, still ছবি) পাঠান।
3. Piper voice নামিয়ে `docs/voice-bakeoff.md` অনুযায়ী bake-off চালিয়ে voice শুনে নম্বর দিন।
4. Groq account ও API key (Phase 10.8-এর জন্য) এখনো বাকি।

### নতুন বা বদলানো ফাইল (মূল zip-এর তুলনায়)

নতুন: `.devcontainer/`, `scripts/{setup.sh,doctor.py}`, `.github/workflows/{ci,remotion-spike}.yml`, `apps/api/app/{system_check.py, llm/suitability.py, routers/{jobs,system}.py, story_engine/{analysis_job,clean,gate}.py}`, `apps/web/src/{components/{job-progress,system-check}.tsx, types/system.ts}`, `apps/video/` (পুরো spike), `assets/{LICENSES.md, fonts/HindSiliguri-Regular.ttf, fonts/OFL-HindSiliguri.txt}`, `docs/{codespaces,voice-bakeoff,update-plan-v2}.md`, `docs/images/{ui-phase9-*,remotion-spike-*}.png`, নতুন test ফাইল ছয়টি ও একটি helper (`tests/api_helpers.py`)।
বদলানো (ছোট, নির্দিষ্ট): `database.py`, `repositories/{projects,batches,renders}.py`, `routers/{projects,storyboard,health}.py`, `schemas/project.py`, `llm/{base,ollama}.py`, `story_engine/analyzer.py`, `render_engine/{service,batch}.py` (race-ঠিক), `config.py`, `deps.py`, `main.py`, `tools/benchmark_tts.py`, web-এর `api.ts`, `types/project.ts`, `layout.tsx`, `projects/[id]/page.tsx`, `llm-status.tsx`, `.env.example`, `README.md`, `.gitignore`।


## Phase 10 — গল্প ঠিকভাবে ভাঙা: Story Engine v2 (২০২৬-১২-০৩)

আপডেট প্ল্যান v2.3-এর Phase 10 (10.1 থেকে 10.8; 10.9 ইচ্ছে করে বাদ)। নিয়ম মানা হয়েছে: বিদ্যমান কাঠামোয় কাজ (পুরোনো one-call analyzer আছে, `STORY_ENGINE=legacy`), কাজ-করা module নতুন করে লেখা নয়, শুধু Phase 10-এর কাজ। নতুন কাজের বিবরণ ও গল্প লেখার নিয়ম: `docs/story-engine.md`।

### সারাংশ: কী চালানো হয়েছে, কী হয়নি

| ধাপ | অবস্থা | প্রমাণ |
| --- | --- | --- |
| 10.1 Segmenter (beat) | **সম্পন্ন ও যাচাইকৃত** | `story_engine/segmenter.py`; বাক্য ও সংলাপ beat, `source_range`, তালিকা এক cluster; 25 test |
| 10.2 Dialogue parser | **সম্পন্ন ও যাচাইকৃত** | Script mode (`নাম: সংলাপ`), `[জায়গা: ...]` নির্দেশ, `—`/`“...”` সংলাপ, tag-বাক্য (`বন্ধু বলল,`), পালা করে কথা, নামহীন চরিত্র |
| 10.3 Story Card | **সম্পন্ন (নকল মডেলে যাচাই)** | `story_card.py`; ইংরেজি ট্যাগ; বাংলা নাম গল্পে আছে কি না যাচাই; ভাঙা শব্দ/loop বাতিল |
| 10.4 Scene Director | **সম্পন্ন (নকল মডেলে যাচাই)** | `director.py`; প্রতি call-এ ≤3 scene; বন্ধ তালিকা `enum` হিসেবে schema-তে; লেখকের নির্দেশ মডেলের ওপরে |
| 10.5 Scene গোছানো ও সময় | **সম্পন্ন; (গ) Condense বাকি** | `planner.py`; ~6 s scene; আগাম দৈর্ঘ্য ও ন্যূনতম scene পাতায় দেখায়; (ক) স্বাভাবিক দৈর্ঘ্য ডিফল্ট, (খ) নিজে ছাঁটা; (গ) condense বানাইনি (নিচে) |
| 10.6 Validators | **সম্পন্ন ও যাচাইকৃত** | `validators.py` + gate-এ যুক্ত; সাতটির প্রতিটি নির্দিষ্ট ভুল ধরে (নিচে) |
| 10.7 Ollama সেটিং | **সম্পন্ন (প্রকৃত Ollama-য় চালানো বাকি)** | `repeat_penalty`, `num_predict`, `stop`, `keep_alive`, temperature; payload-এ শুধু set করলে যায় |
| 10.8 Groq adapter | **সম্পন্ন (আসল Groq-এ চালানো হয়নি)** | নিচে: আসল localhost HTTP সার্ভারে SSE, 429, key, বন্ধ model, cache, cancel পরীক্ষিত |
| 10.9 Condense mode | **বানাইনি** | প্ল্যানে ঐচ্ছিক ও ডিফল্ট বন্ধ ছিল; লাইন-প্রতি অনুমোদনের UI লাগে |

### সবচেয়ে গুরুত্বপূর্ণ: কী মাপা হয়নি

- **কোনো আসল model-এ চালানো হয়নি।** এই sandbox-এ Ollama নেই, Groq পৌঁছানো যায় না (key-ও নেই)। সব end-to-end test একটি **নকল মডেল** (`tests/story_v2_fakes.py`) দিয়ে, যে ভালো মডেলের মতো উত্তর দেয় এবং ইচ্ছে করে ভুলও করতে পারে। তাই যা প্রমাণিত: **কোডের অংশ** (গল্প বদলায় না, ভাঙা উত্তর ধরা পড়ে, retry, cancel, gate)। যা প্রমাণিত **নয়**: আসল 3B/7B/Groq মডেল জায়গা, জিনিস ও ভঙ্গি **কতটা ঠিক** বাছে। সেই সংখ্যা `python -m tools.eval_story --llm configured` দিয়ে আপনার কাছে বা Codespace-এ মাপতে হবে।
- **G3 (`my life my rules`) চালানো হয়নি।** গল্পের হুবহু লেখা আমার কাছে নেই, আর আপনার গল্পে আমার বানানো লাইন বসাতে চাইনি। লেখাটি `apps/api/tests/fixtures/golden/g3_my_life_my_rules.bn.txt`-এ পেস্ট করলেই scorecard চলবে (নিচে "আপনার করণীয়")।
- **Fixture যা বানিয়েছি:** G1 (ছাত্র-শিক্ষক-গ্রন্থাগারিক, Script mode, নির্দেশসহ) ও G4 (গ্রামীণ লোককাহিনি, গদ্য, `—` ও `“”` সংলাপ)। দুটোই আমার লেখা মৌলিক গল্প, **আপনি একবার পড়ে দেখুন** (ভাষা স্বাভাবিক কি না)। G2/G2b (ইতিহাস/ইসলামিক, আপনার তথ্য-যাচাই লাগবে) ও G5 এখনো নেই: Phase 15/16-এর কাজ।
- **Groq আসল সার্ভারে চালানো হয়নি।** adapter OpenAI-সামঞ্জস্যপূর্ণ API ধরে লেখা ও একটি নকল Groq সার্ভারে পরীক্ষিত। আমি Groq-এর নথি ও changelog (২০২৬-১২-০৩-এ পড়া) থেকে জেনেছি: JSON mode (`response_format: json_object`) আছে; `llama-3.3-70b-versatile` ও `llama-3.1-8b-instant` **২০২৬-০৮-১৬ থেকে বন্ধ**; `openai/gpt-oss-20b/120b` আছে। তবু আসল API কেমন সাড়া দেয় (যেমন `reasoning_effort` কোন model নেয়) আমি দেখিনি।

### Tests

| | আগে (Phase 9) | এখন |
| --- | --- | --- |
| Backend (`pytest`) | 916 pass | **1089 pass, 0 fail, 0 skip** (তিনটি ভাগে চালানো; sandbox-এর ৩০০ s সীমার জন্য) |
| নতুন test | | **173**: segmenter 25, vocabulary ও নির্দেশ 14, planner ও বক্তা 14, Story Card ও Director 25, পাইপলাইন 26, validator 21, Groq/cache/fallback 27, Ollama সেটিং 4, job ও API 13, scorecard 4 |
| Web `tsc --noEmit` | পাস | পাস |
| ব্রাউজার (headless Chromium, 390x844) | | scene card, জায়গার তালিকা বেছে সংরক্ষণ, stats বাক্য: **0টি console/page error**; ছবি: `docs/images/ui-phase10-*.png` |

**বিদ্যমান কোনো test বদলাতে হয়নি** (Phase 9-এ analyze `202` হওয়ায় যা করতে হয়েছিল, এবার তা হয়নি): পুরোনো engine ও পুরোনো storyboard এর পথ অক্ষত রাখার ফল। System check-এর LLM সারির লেবেল Groq-ও দেখাতে এখন `Language model (Ollama)` বা `Language model (Groq)`; (শুধু check নিজে ভেঙে পড়লে যে সাধারণ লেবেল ছাপে সেটি `Language model`)।

**Mutation যাচাই (ইচ্ছে করে কোড ভেঙে test ধরে কি না):** ছয়টি ভাঙা: সংলাপের শেষ অক্ষর হারানো, coverage সবসময় পাস, speaker-tag বাদ না দেওয়া, Groq-র 429-এ অপেক্ষা না করা, ব্যর্থ সার্ভিস fallback-এ ঢাকা, ভাঙা শব্দ অনুমোদন। **একটি প্রথমে ধরা পড়েনি** (সংলাপের শেষ অক্ষর): আমার test `compare_key` দিয়ে তুলনা করত, যা যতিচিহ্ন বাদ দেয়। অক্ষরে-অক্ষরে strict test যোগ করে আবার ভেঙে দেখেছি: এবার ধরা পড়ে। এখন ছয়টিই ধরা পড়ে।

### পরীক্ষা চালানোর সময় ধরা পড়া ভুল (সবগুলো ঠিক করা)

1. **Planner-এ অসীম loop:** খুব লম্বা গল্পে "প্রতি scene-এ ≤5 beat" নিয়মের কারণে scene সংখ্যা ৬০-এ নামতেই পারত না, অথচ loop শুধু সময়ের লক্ষ্য বাড়াত। test ঝুলে গিয়েছিল। এখন beat-সীমা, অনুচ্ছেদ-সীমা ও ন্যূনতম দৈর্ঘ্য একসঙ্গে বাড়ে; তাতেও না ধরলে পরিষ্কার ত্রুটি ("গল্পটি ~N মিনিটের, ভাগ করুন")।
2. **ব্যর্থ সার্ভিস চুপচাপ ঢাকা:** মডেল প্রতি call-এ HTTP 500 দিলেও pipeline "fallback card" দিয়ে খালি storyboard বানিয়ে ফেলছিল। এখন পার্থক্য: মডেল **উত্তর দিয়েছে কিন্তু ভুল** (retry, তারপর নিরাপদ ট্যাগ + লাল চিহ্ন) বনাম **সার্ভিস ব্যর্থ** (retry, তারপর job ব্যর্থ ও কারণ)। Groq-র `json_validate_failed` প্রথম ধরনের।
3. **Quote-এ একাধিক বক্তা:** `“আসব?” বলল সে। “না,” বলল মা, “এখন নয়।”` ভুল বক্তার সঙ্গে জুড়ত। tag-কে "আগের quote-এর শেষ" বনাম "পরের quote-এর শুরু" হিসেবে আলাদা করে ঠিক করেছি।
4. **tag-বাক্য লাইনের শেষে:** `ঘাটে বসে ছিল মিরা। সে মাঝির দিকে তাকিয়ে বলল,` (পরের লাইনে সংলাপ): শুধু "পুরো লাইন tag" ধরত। এখন শেষ বাক্যটি tag হলে আগের বাক্য narration থাকে।
5. `[জায়গা: ...]`-এর লাইন গুনে তিন লাইনের অনুচ্ছেদকে তালিকা (cluster) ধরত; এখন নির্দেশ-লাইন গোনা হয় না।
6. আমার নিজের test-এ দুটি ভুল (যে scene-এ সংলাপ নেই সেটি বদলে বদল ধরার আশা)। প্রোডাক্টের ত্রুটি নয়।

### Phase 10-এ যা বদলেছে (আচরণ): আপনার জানা দরকার

**গল্প ও storyboard**
- **Narration ও সংলাপ আপনার লেখা হুবহু (অক্ষরে-অক্ষরে, শুধু Unicode NFC)।** মডেল বাংলা লেখে না। প্রতিটি scene-এর narration বা সংলাপ এক বা একাধিক beat থেকে কপি।
- **এখন storyboard-এ কিছু লেখা ইংরেজি:** `summary` (মডেলের দেওয়া ইংরেজি এক বাক্য), scene `title` (ইংরেজি, যেমন "Window at night"), `mood`, `location`, `visual_description`। বাংলা শুধু আপনার লেখা (narration, সংলাপ, চরিত্রের নাম, `###` শিরোনাম)। আগে title/summary বাংলায় মডেলের লেখা ছিল (সেখান থেকেই `নিwebtokenমম`)।
- **`বন্ধু বলল,` ধরনের tag-বাক্য আর পড়া হয় না** (ডিফল্ট; `STORY_DROP_SPEAKER_TAGS=0` দিলে narration হিসেবে পড়া হবে)। তবে মডেলকে "stage direction" হিসেবে দেখানো হয়।
- **Scene এখন ছোট ও বেশি:** ~6 সেকেন্ড; 28 অনুচ্ছেদের গল্প আর ২টি scene নয় (পরীক্ষায় ≥14)। গল্প স্বাভাবিক গতিতে ৬০ সেকেন্ডের বেশি হওয়ার সম্ভাবনা বেশি (প্ল্যানের নিজের অনুমান), কারণ আমরা আর গল্প ছাঁটি না (আপনার সিদ্ধান্ত: স্বাভাবিক দৈর্ঘ্য); আসল দৈর্ঘ্য G3 দিয়ে মাপা হবে।
- **Scene ভাঙা আনুমানিক:** কোড জায়গা-বদল ধরে অনুচ্ছেদ-সীমা ও আপনার `[জায়গা: ...]` থেকে; একই অনুচ্ছেদের মাঝে জায়গা বদলালে একটি scene-এ ভুল জায়গা আসতে পারে।
- নতুন optional field: `Scene.direction` (ট্যাগ: জায়গা, জিনিস, ভঙ্গি, shot, flags, উৎস)। পুরোনো storyboard-এ নেই; তাতে সমস্যা নেই।
- **বক্তা অজানা হলে** `unknown_speaker` নামে একটি চরিত্র তৈরি হয় এবং gate সমস্যা দেখায়; কোনো অনুমান করা চরিত্রকে লাইন দেওয়া হয় না।

**Approve gate (এখন আসল কাজ করে)**
- Coverage (গল্পের সব শব্দ, একই ক্রমে, ≥98%), গল্পে নেই এমন লেখা, পুনরাবৃত্ত বাক্য, ভাঙা শব্দ, ইংরেজি field-এ বাংলা, তালিকার বাইরের ট্যাগ, অজানা জায়গা/বক্তা, খুব কম scene, বোঝা-না-যাওয়া `[...]`।
- Coverage **শব্দ** মেলায়, **যতিচিহ্ন ও ফাঁকা নয়**: একটি `।` বদলালে gate ধরবে না (অক্ষরে-অক্ষরে নিশ্চয়তা pipeline-এর test-এ, gate-এ নয়)। ইচ্ছাকৃত নকশা, নইলে ফাঁকা বদলালেই সমস্যা দেখাত।
- এই সবই শুধু **engine v2-র storyboard-এ** (যাতে `direction` আছে) চলে; পুরোনো বা হাতে বানানো storyboard-কে গল্পের সঙ্গে মেলানো হয় না। ব্যতিক্রম: ভাঙা শব্দ ও পুনরাবৃত্তি-loop সবজায়গায় চলে।
- Editor-এ সমস্যা ঠিক করলে নিজে সরে যায়। নতুন: scene edit-এ **"Place for the picture"** তালিকা (`GET /api/vocabulary`)।

**Model ও provider**
- `STORY_ENGINE=v2` ডিফল্ট (`.env`)। **কোডে `Settings(...)` হাতে বানালে ডিফল্ট `legacy`**, যাতে পুরোনো test ও ব্যবহার না ভাঙে; `get_settings()` env থেকে `v2` ধরে।
- Ollama: `OLLAMA_REPEAT_PENALTY=1.15` (আমার শুরুর অনুমান, মেপে ঠিক হয়নি), `OLLAMA_KEEP_ALIVE=10m`, `OLLAMA_TEMPERATURE=0.2`। **এই মান আসল Ollama-য় মাপা হয়নি**; লুপ থাকলে বাড়ান, উত্তর অদ্ভুত হলে কমান।
- `model_hint`-এর লেখা বদলেছে: 3B model-ও এখন চলে কারণ সে শুধু ট্যাগ দেয় ("short English tags")। বাংলা ভুল পড়ার সম্ভাবনা আছে বলে scene-এ দেখে নিতে বলে।
- **Groq (ঐচ্ছিক):** `LLM_PROVIDER=groq`, `GROQ_API_KEY`, `GROQ_MODEL`। **`GROQ_MODEL`-এর কোনো ডিফল্ট নেই** (Groq model বন্ধ করে দেয়; System check model আছে কি না দেখে)। সীমা পেলে বা Groq বন্ধ থাকলে বাকি কাজ local Ollama-য় চলে ও কারণ লেখা থাকে। ভুল key বা বন্ধ model **চুপচাপ ঢাকা হয় না** (ত্রুটি দেখায়)। গ্রহণ-করা উত্তর `storage/llm_cache/`-এ cache হয় (পুনরায় চালালে কোটা খরচ নেই; বাতিল-করা উত্তর cache হয় না)।
- **গোপনীয়তা:** Groq ব্যবহার করলে **গল্পের লেখা Groq-এ যায়**। পাতার সূচকে ("… on groq, story text is sent there") ও System check-এ স্পষ্ট লেখা আছে। Groq-এর ডেটা-নীতি আপনাকে একবার দেখে নিতে হবে।
- `/api/health`-এ নতুন `provider`, `cloud` (আগের `ollama` key একই নামে আছে)।

### Golden scorecard (নকল মডেলে, শুধু কোডের অংশ)

`python -m tools.eval_story tests/fixtures/golden/g1_dialogue_script.bn.txt tests/fixtures/golden/g4_folk_prose.bn.txt`: দুটিতেই সব মাপা লক্ষ্য পূরণ।

| মাপ | G1 (Script) | G4 (গদ্য) | লক্ষ্য |
| --- | --- | --- | --- |
| Coverage / গল্পে নেই এমন লেখা | 100% / 0 | 100% / 0 | 100% / 0 |
| পুনরাবৃত্ত বাক্য / ভাঙা শব্দ | 0 / 0 | 0 / 0 | 0 / 0 |
| Scene | 12 (ন্যূনতম 6) | ন্যূনতম পার | ≥ ন্যূনতম |
| বক্তা শুদ্ধ (G1: আমার লেখা expectation ফাইলের সঙ্গে) | 11/11 | **মাপা হয়নি** | 100% |
| অজানা বক্তা / অমীমাংসিত জায়গা / চুপচাপ ডিফল্ট | 0 / 0 / 0 | 0 / 0 / 0 | 0 |
| জায়গা expectation-এর সঙ্গে মেলে (G1: 5টি scene) | 5/5 | নেই | ≥ 90% |

**এই সংখ্যার সীমা:** নকল মডেল সব scene-এ একই জায়গা (`library`) বা লেখকের নির্দেশ বসায়; তাই "জায়গা মেলে" G1-এ প্রধানত **আপনার `[জায়গা: ...]` নির্দেশ** মাপছে, মডেলের বুদ্ধি নয়। G4-এর বক্তা-শুদ্ধতা মাপিনি (সর্বনাম `সে` বক্তার ক্ষেত্রে মডেলের উত্তরের ওপর নির্ভর, নকল মডেল সেটি ঠিকভাবে পারে না)। Audio QA, burned subtitle, loudness, চলমান frame: পরের phase-এর।

### সিদ্ধান্ত ও সতর্কতা

- **Scene সংখ্যার সীমা:** প্ল্যান বলেছিল ন্যূনতম `ceil(দৈর্ঘ্য / 6 s)`। pipeline সেটাই লক্ষ্য রাখে (~6 s scene)। কিন্তু **gate-এর সীমা `ceil(দৈর্ঘ্য / 10 s)`** (আমার সিদ্ধান্ত): পরে কেউ scene হাতে মিলিয়ে দিলে যেন আটকে না যায়। `planner.py`-এর `SCENE_FLOOR_SECONDS` বদলালেই হয়।
- **একটি Director call ≤3 scene বা ≤5 beat** (প্ল্যানের "৩-৫ beat" মেনে); G1-এ (15 beat, 12 scene) 1 Story Card + 4 Director call।
- **Phase 11-এর জন্য বীজ:** `assets/vocab/*.json` (12টি ফাইল; জায়গা 34, জিনিস 40, ভঙ্গি 17, অভিব্যক্তি 15, রূপক 12, শব্দ 12...)। প্ল্যানের Appendix C ও 11.5-এর তালিকা ধরে; প্রতি এন্ট্রিতে বাংলা-ইংরেজি প্রতিশব্দ। **তালিকার অনেক id (বসা, জানালার পাশে, বই, ল্যাপটপ...) এখনো আঁকা যায় না**: ট্যাগ গল্পের সত্য বলে, Phase 11 ছবি আঁকবে ও Resolver মেলাবে।
- **নামহীন চরিত্র** (`বন্ধু`) নিজে চরিত্র হয়; "মানুষ/সমাজ" `groups` হিসেবে Story Card-এ থাকে, কিন্তু storyboard-এ এখনো কোনো রূপ নেই (Phase 11.6)।
- চরিত্রের চেহারা বন্ধ তালিকা থেকে: মডেল না পারলে চেহারা **খালি** রাখা হয় (ডিফল্ট চেহারা নয়) এবং gate "Characters tab-এ বর্ণনা দিন" বলে।
- Story Card-এর **রং** (`colors`) মডেল ১৪টি রঙের তালিকা থেকে বাছে, যাতে দুজন একই পোশাকে একই রং না হয়।
- **এখনো নেই:** উদ্ধৃতির ভেতর উদ্ধৃতি সংলাপ ধরা; Condense mode (10.9); ছবি আঁকা (Phase 11); `card`/`prop_text` নির্দেশ (Phase 16: এখন শুধু `info:` flag)।
- `apps/web/node_modules` ও `.next` zip-এ নেই। UI যাচাই `next dev` মোডে, ফোনের মাপের headless Chromium-এ; আসল ফোনে নয়।

### আপনার করণীয়

1. **G3 গল্পের হুবহু লেখা** `apps/api/tests/fixtures/golden/g3_my_life_my_rules.bn.txt`-এ রাখুন (বা এখানে পাঠান)। তারপর `cd apps/api && python -m tools.eval_story tests/fixtures/golden/g3_my_life_my_rules.bn.txt`। আপনি জানেন এমন বক্তা/জায়গা লিখে রাখলে (`g3_my_life_my_rules.expect.json`, G1-এরটি নমুনা) scorecard সেটির সঙ্গে মেলাবে।
2. G1 ও G4 গল্প দুটি পড়ে দেখুন: স্বাভাবিক লাগে কি না।
3. **আসল model-এ মাপুন:** `python -m tools.eval_story <গল্প> --llm configured`। প্রথমে Ollama-র 3B ও 7B-তে (দুটিতে `OLLAMA_MODEL` বদলে), তারপর Groq-এ। ফলের scorecard পাঠান: এর ওপর ভিত্তি করে ডিফল্ট model ও `OLLAMA_REPEAT_PENALTY` ঠিক হবে।
4. Groq: https://console.groq.com/keys থেকে key, Codespaces secret `GROQ_API_KEY`; `GROQ_MODEL` বাছুন https://console.groq.com/docs/models থেকে (আমার চোখে পড়া সম্ভাব্য প্রার্থী: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`; যাচাই করে নিন); আপনার account-এর rate limit সংখ্যা limits পাতায়; Groq-এর ডেটা-নীতি পড়ে নিন।
5. Codespace নতুন করে খুলে System check সবুজ কি না, আর একটি আসল গল্পে Analyze চালিয়ে ফল দেখুন (Phase 9-এর বাকি কাজের মতোই)।

### নতুন বা বদলানো ফাইল (Phase 9 zip-এর তুলনায়)

নতুন: `apps/api/app/story_engine/{segmenter,hints,vocab,textutil,speakers,planner,story_card,director,assemble,pipeline,validators,overview}.py`, `apps/api/app/llm/{groq,cache,fallback,factory}.py`, `apps/api/app/routers/vocabulary.py`, `apps/api/tools/eval_story.py`, `assets/vocab/*.json` (12টি), `docs/story-engine.md`, `docs/images/ui-phase10-*.png`, `apps/api/tests/{story_v2_fakes.py, fixtures/golden/*, test_story_{segmenter,vocab_hints,planner_speakers,card_director,pipeline,validators,engine_v2_api}.py, test_llm_groq.py, test_ollama_options.py, test_eval_story.py}`।
বদলানো (ছোট, নির্দিষ্ট): `schemas/story.py` (+ঐচ্ছিক `direction`), `schemas/project.py` (stats-এ নতুন field), `story_engine/{analysis_job,analyzer,gate,llm_schema}.py`, `llm/{base,ollama,suitability}.py`, `routers/{projects,storyboard,health}.py`, `system_check.py`, `config.py`, `deps.py`, `main.py`, web-এর `scene-editor.tsx`, `storyboard-view.tsx`, `llm-status.tsx`, `projects/[id]/page.tsx`, `lib/api.ts`, `types/{story,project,system}.ts`, `.env.example`, `.gitignore`, `README.md`।
`analyzer.py`-এর একমাত্র বদল: পুরোনো one-call মডেলকে `direction` field চাওয়া থেকে আটকানো (নইলে schema তাকে বাধ্যতামূলক করে দিত)।


## Phase 11 — Scene Graph, Asset Kit ও Resolver: প্রথম অংশ (২০২৬-১২-০৫)

আপডেট প্ল্যান v2.3-এর Phase 11, **প্ল্যানের "ভেতরের ক্রম" মেনে প্রথম দুই ধাপ**: (১) ভুল দেখা যায়: Scene Graph, Resolver, Coverage Report, Approve gate; (২) Golden Story ও কথোপকথনের জন্য ন্যূনতম asset। নিয়ম মানা হয়েছে: বিদ্যমান কাঠামোয় কাজ (পুরোনো keyword পথ ও পুরোনো storyboard অক্ষত), কাজ-করা module নতুন করে লেখা নয় (নতুন কাজ নতুন ফাইলে; পুরোনো ফাইলে ছোট নির্দিষ্ট বদল, নিচে তালিকা), শুধু Phase 11-এর কাজ।

### সারাংশ: কী চালানো হয়েছে, কী হয়নি

| ধাপ | অবস্থা | প্রমাণ |
| --- | --- | --- |
| 11.1 Scene Graph v1 | **সম্পন্ন** (`uid` এখনও scene id থেকে তৈরি, আলাদা করে জমানো নয়) | `schemas/scene_graph.py` (Pydantic), `visual_engine/scene_graph.py`, `GET /api/projects/{id}/scene-graph`; Appendix A-র সব field |
| 11.2 বন্ধ শব্দভান্ডার | **আগেই ছিল (Phase 10)**; এবার ছবির সঙ্গে জোড়া | `visual_engine/registry.py`: প্রতিটি id `exact` / `close` / `none`; `/api/vocabulary` এখন `art` দেখায় |
| 11.3 Resolver (confidence) | **সম্পন্ন ও যাচাইকৃত** | `visual_engine/resolver.py`; ডিফল্ট `field` আর বসে না; 0.6-এর নিচে `unresolved` |
| 11.4 Coverage Report (UI) | **সম্পন্ন; ফোনের মাপে headless Chromium-এ যাচাই** | scene-কার্ডে chip (সবুজ/হলুদ/লাল, সঙ্গে লেখা), লাল জায়গায় এক ট্যাপে বিকল্প, প্রকল্পের সারাংশ; Approve gate-এ যুক্ত |
| 11.5 Asset Kit v1 | **আংশিক**: ন্যূনতম + কথোপকথনের জায়গা সম্পন্ন; পুরো তালিকা নয় | নিচের টেবিল |
| 11.6 Character Studio | **করা হয়নি** | character sheet, wardrobe slot, ভিড়/extras, rig-এর বাকি অংশ (পেছন ফেরা, পাশ-মুখ) |
| 11.7 Shot planner | **করা হয়নি** | scene-এর `shot` ট্যাগ গ্রাফে আছে, কিন্তু একাধিক shot-এ ভাগ ও framing-বৈচিত্র্য নেই |
| 11.8 Tier 2 AI background | **করা হয়নি** (প্ল্যানে ডিফল্ট বন্ধ, provider অনির্ধারিত) | |
| 11.9 License register | **নতুন কিছু লাগেনি** | নতুন সব ছবি কোডে আঁকা; কোনো বাইরের ফাইল যোগ হয়নি, তাই `LICENSES.md` অপরিবর্তিত |

**Asset kit: আগে বনাম এখন (vocabulary-র সংখ্যার বিপরীতে)**

| | আগে | এখন | বাকি |
| --- | --- | --- | --- |
| জায়গা (34) | 7 নিজের ছবি | **23 নিজের + 7 কাছাকাছি (হলুদ)** | **4টির ছবি নেই**: রান্নাঘর, হাসপাতাল, ক্যাফে, মসজিদের সামনে |
| জিনিস (40) | 10 | **40** (36টি আঁকা + চাঁদ/সূর্য/মেঘ/তারা আকাশ নিজে আঁকে) | নেই |
| ভঙ্গি (17) | 3 | **13 নিজের + 3 কাছাকাছি** (পাশ থেকে হাঁটা, হাসা, কাঁদা) | **পেছন ফেরা নেই** |
| মুখ (15) | 10 | **15** | নেই |
| প্রতীক (12) | 0 | **4**: ভিড়ের silhouette + প্রশ্ন-bubble, একই পথে সারি, puppet-এর সুতো, ফাঁকা খাতা | **8টির নেই**: দুই-ভাগ রাস্তা, মুখোশ ও মঞ্চ, দেয়ালঘড়ি, শিকল, সিঁড়ি, সূর্যোদয়, আয়না, টানা হাত |

প্ল্যানের "জায়গা ~30, জিনিস ~100" লক্ষ্য **পূরণ হয়নি**: vocabulary-র ৩৪ জায়গা ও ৪০ জিনিস ধরে কাজ করেছি, আর ১০০ জিনিসে পৌঁছাতে vocabulary-ই বাড়াতে হবে (সেটি আলাদা সিদ্ধান্ত)। ছবি: `docs/images/phase11-places.jpg`, `phase11-props.jpg`, `phase11-poses.jpg`।

### সবচেয়ে গুরুত্বপূর্ণ: কী মাপা বা যাচাই হয়নি

- **ছবির মান আমি নিজে রেন্ডার করা ছবি দেখে বিচার করেছি; আপনার চোখের review বাকি।** `docs/images/phase11-golden-table-16x9.jpg` ও `-9x16.jpg` (১৬টি দৃশ্য) আর `phase11-places.jpg`, `phase11-poses.jpg`, `phase11-props.jpg` দেখে বলুন কোনটি "সরল/ভুল" লাগছে। আমার নিজের চোখে: ঘরগুলো পড়ার মতো; বসার ভঙ্গি ও চেয়ার ঠিক; কিছু জায়গায় ছবি সরল (যেমন রিকশা, ক্লাসরুমের পেছনের ডেস্ক); `sit_floor`-এ পায়ের অংশ অগোছালো।
- **G3 (`my life my rules`) চালানো হয়নি**, কারণ গল্পের হুবহু লেখা repo-তে নেই (Phase 10-এর মতোই)। বদলে প্ল্যানের অংশ 6-এর টেবিলটি আমি ডিরেক্টরের ট্যাগ হিসেবে লিখে (`tests/test_visual_phase11.py::GOLDEN_TABLE`, ১৬টি দৃশ্য) Resolver-এ চালিয়েছি: **জায়গা 100% সবুজ, জিনিস 100% সবুজ, লাল 0টি**। কিন্তু এটি **আমার লেখা ট্যাগ**, আসল মডেল এই ট্যাগ দেবে কি না তা আলাদা প্রশ্ন (আসল মডেলে এখনও কিছু চালানো হয়নি)। প্রতীক: ৯টি চাওয়ার মধ্যে ৭টির ছবি আছে, ২টির নেই (মুখোশ ও মঞ্চ, দুই-ভাগ রাস্তা), দুটোই হলুদ।
- **confidence-এর সংখ্যাগুলো প্রারম্ভিক সূত্র** (docs/visual-engine.md-এ লেখা), আসল গল্পে মেপে ঠিক হয়নি। কাছাকাছি-ছবির সংখ্যা (0.62 থেকে 0.80) আমার হাতে বাছা।
- **`npm run build` এই sandbox-এ চলেনি** (Google Fonts-এ পৌঁছানো যায় না: `Hind Siliguri` ফেচ ব্যর্থ)। `tsc --noEmit` পাস, আর `next dev`-এ ফোনের মাপের (390x844) headless Chromium-এ পাতা খুলে chip, এক-ট্যাপ বিকল্প ও সারাংশ চালিয়ে **০টি console/page error**; আসল ফোনে নয়। CI-তে build চালিয়ে দেখুন।
- **Remotion spike (9.8) ও Local TTS bake-off (9.9)-র ফল এখনও আসেনি**, তাই asset-এর ফরম্যাট (React SVG নাকি Python SVG) বদলাইনি: **Python SVG-ই থাকল**। spike পাস করলে এই অংশের ছবিগুলো React component-এ নেওয়া একটি আলাদা কাজ হবে (আকার কম নয়)।
- ভিডিও রেন্ডারে নতুন ছবি আসল GitHub Actions-এ চালানো হয়নি। frame-rasterizer (ffmpeg + librsvg) এই sandbox-এ সব নতুন ছবি আঁকতে পেরেছে (contact sheet সেভাবেই বানানো), কিন্তু পুরো ভিডিও render চালাইনি।

### Tests

| | আগে (Phase 10) | এখন |
| --- | --- | --- |
| Backend (`pytest`) | 1089 pass | **1152 pass, 0 fail, 0 skip** (দুই ভাগে চালানো; sandbox-এর ৩০০ s সীমার জন্য) |
| নতুন test | | **63** (`tests/test_visual_phase11.py`): registry, আঁকা, Resolver, বসানো, Scene Graph, gate, API, golden টেবিল |
| বদলানো পুরোনো test | | **৫টি, সবই সংখ্যা/আকার**: catalog-এর সংখ্যা (জায়গা 10 থেকে 24, জিনিস 10 থেকে 36, মুখ 15, ভঙ্গি 14) তিন জায়গায়; `/api/vocabulary` উত্তরে `art` field। কোনো আচরণ-test দুর্বল করা হয়নি। |
| Web `tsc --noEmit` | পাস | পাস |

**Mutation যাচাই** (ইচ্ছে করে কোড ভেঙে test ধরে কি না): আটটি ভাঙা: ছবি-না-থাকা জায়গায় চুপচাপ ডিফল্ট বসানো; সময়ের শাস্তি বাদ; gate-এ জিনিস না দেখা; ডিরেক্টরের pose উপেক্ষা; লেখকের সামনে ডেস্ক না বসানো; ছোট জিনিস ডেস্কে না তোলা; প্রতীক না আঁকা; ব্যবহারকারীর বাছাই গল্পের কাছে হার। **আটটিই ধরা পড়েছে (8/8)**।

### পরীক্ষা চালানোর সময় ধরা পড়া ভুল (সবগুলো ঠিক করা)

1. **ছাদের নিচু দেয়াল চরিত্রের পা ঢেকে দিচ্ছিল** (সামনের layer-এ ছিল); পেছনে সরানো।
2. **ক্যাম্পাস গেটের লোহার শিক চরিত্রের মুখের ওপর পড়ছিল**; চরিত্রের পেছনের layer-এ।
3. **puppet-এর সুতো রাতে অদৃশ্য** (গাঢ় রং গাঢ় আকাশে); রাতে ফিকে।
4. **`think_chin` (থুতনিতে হাত) প্রথমে বুকে হাত দেখাচ্ছিল:** বাহুর দৈর্ঘ্যে থুতনি পর্যন্ত পৌঁছাতে কনুইয়ের সীমা 140° থেকে 165° করতে হয়েছে (`rig.JOINT_LIMITS`; এটি বিদ্যমান ফাইলে একটি সংখ্যার বদল)।
5. **ক্লাসরুমে চাওয়া ঘড়ি জানালার ওপর বসছিল**; ক্লাসরুমের নিজের ঘড়ি আছে, তাই `wall_clock` ওই জায়গায় "ব্যাকগ্রাউন্ডে আঁকা" ধরা হয়েছে, আর দেয়ালের slot সরানো হয়েছে।
6. **ডেস্ক শিশুর মতো ছোট দেখাচ্ছিল**; উচ্চতার ভাগ 0.15 থেকে 0.18।
7. আমার test-এ দুটি ভুল (`joints_at`-এর signature; প্রতীক গোনা ৮ নয় ৭)। প্রোডাক্টের ত্রুটি নয়।

### Phase 11-এ যা বদলেছে (আচরণ): আপনার জানা দরকার

- **সব পুরোনো ফ্রেম "Outdated" দেখাবে:** `RENDER_VERSION` 1 থেকে 2 (composition-এ রিপোর্ট, প্রতীক ও নতুন জিনিস যোগ হওয়ায়)। আবার Generate চাপতে হবে।
- **Engine v2-এর storyboard-এ ছবি-না-থাকা জায়গা এখন ধূসর "ছবি নেই" ব্যাকগ্রাউন্ডে আঁকা হয়** (আগে চুপচাপ `field`), আর Approve বন্ধ হয় (কারণ ও বিকল্পসহ বার্তা)। "Warning সহ approve" আগের মতোই চলে। **পুরোনো storyboard (ডিরেক্টরের ট্যাগ নেই) আগের মতো চলে**, গেট আটকায় না; কিন্তু scene-কার্ডে "এগুলো keyword-এর অনুমান" লেখা ও হলুদ চিহ্ন আসে।
- **অজানা `pose` (মডেল দেয়নি) এখন হলুদ** ("দাঁড়ানো, কারণ ভঙ্গি দেওয়া হয়নি"), লাল নয়। আসল মডেল প্রায়ই pose না দিলে বেশির ভাগ scene হলুদ দেখাবে; সেটি ঠিক বলে ধরেছি, তবে বিরক্তিকর লাগলে সীমা বদলানো সহজ।
- **হাওয়া/আবহাওয়া:** engine v2 scene-এ আবহাওয়া এখন ডিরেক্টরের ট্যাগ থেকে (আগে লেখার keyword)। আপনার নিজের বাছাই সবসময় ওপরে।
- **ব্যবহারকারীর জিনিস-বাছাই এখনও সর্বোচ্চ ৩** (Phase 4-এর নিয়ম ও test), কিন্তু ডিরেক্টরের দেওয়া জিনিস এক ছবিতে সর্বোচ্চ ৫টি আঁকা হয়। **আপনার সিদ্ধান্ত লাগবে:** ব্যবহারকারীর সীমাও ৫ করব কি না।
- লেখা/টাইপ করার ভঙ্গিতে (`write_type`) ডেস্ক না চাওয়া হলেও যোগ হয়, রিপোর্টে "implied" (উৎস) লেখা থাকে।
- `/api/vocabulary`-র প্রতি এন্ট্রিতে নতুন field `art`; scene editor-এর "Place for the picture" তালিকায় "(no picture yet)" / "(close picture)" লেখা আসে।
- নতুন endpoint: `GET /api/projects/{id}/scene-graph`। `GET /visual`-এ `coverage` (প্রকল্প ও প্রতি scene)।
- `python -m tools.eval_story`-তে দুটি নতুন লাইন: "Pictures missing ... (red, blocks approval)" ও "Places that have a picture"। G1 (নকল মডেলে): সবুজ।

### আপনার করণীয়

1. **ছবিগুলো দেখুন** (`docs/images/phase11-*.jpg`) ও বলুন কোনগুলো সরল/ভুল লাগছে, কোনগুলো আগে ঠিক করব।
2. Codespace-এ নতুন zip খুলে **Visuals অংশে "Picture check" প্যানেল** দেখুন; যেকোনো একটি project-এ Analyze চালিয়ে দেখুন আসল মডেল কতগুলো scene হলুদ/লাল দেয়।
3. **সিদ্ধান্ত:** (ক) ব্যবহারকারীর জিনিস-সীমা ৩ থেকে ৫? (খ) পরের অংশে কোনটি আগে: বাকি ৪টি জায়গা, ৮টি প্রতীক, `turn_back`, নাকি Character Studio (11.6)? (গ) প্ল্যানের "জিনিস ~100" চাইলে vocabulary বাড়াতে হবে: কোন কোন জিনিস চান?
4. আগের বাকি কাজ: **Remotion spike (9.8)** ও **Local TTS bake-off (9.9)** GitHub Actions-এ চালিয়ে ফল জানান (asset-এর ফরম্যাট ও কণ্ঠ-পরিকল্পনা এতে আটকে আছে); G3-এর হুবহু লেখা fixture-এ রাখা।
5. CI-তে `npm run build` সবুজ কি না দেখুন (এখানে চালানো যায়নি)।

### নতুন বা বদলানো ফাইল (Phase 10 zip-এর তুলনায়)

নতুন: `apps/api/app/visual_engine/{places,props_more,poses,metaphors,registry,resolver,coverage,scene_graph}.py`, `apps/api/app/schemas/scene_graph.py`, `apps/api/tests/test_visual_phase11.py`, `apps/web/src/components/coverage-report.tsx`, `docs/images/phase11-*.jpg`, `docs/images/ui-phase11-*.png`।
বদলানো (ছোট, নির্দিষ্ট): `visual_engine/composer.py` (`compose_scene` Resolver ব্যবহার করে; নতুন জিনিস বসানোর helper; পুরোনো ১০ জিনিসের বসানো একই), `visual_engine/library.py` (নতুন id-র নাম; `match_background` যা চুপচাপ ডিফল্ট ছাড়া মেলায়, পুরোনো `classify_background` তার ওপর), `visual_engine/characters.py` (বসা ভঙ্গি, চেয়ার, পাঁচটি নতুন মুখ, হাতে ফোন), `visual_engine/rig.py` (নতুন ভঙ্গি clip; কনুইয়ের সীমা 165), `visual_engine/backgrounds.py` ও `props.py` (নতুন drawer খুঁজে নেওয়ার ছোট lookup; `draw_prop` `state` নেয়), `visual_engine/svg.py` (প্রতীকের layer; ঘড়ির `state`), `visual_engine/service.py` (coverage ও scene graph), `schemas/visual.py` (coverage field), `routers/visual.py`, `routers/storyboard.py` (gate-এ ছবির সমস্যা), `routers/vocabulary.py` (`art`), `tools/eval_story.py`, `apps/web/src/types/visual.ts`, `components/visual-studio.tsx`, `components/scene-editor.tsx`, `lib/api.ts`, `docs/visual-engine.md`; test: `test_visual_library.py`, `test_visual_service.py`, `test_api_visual.py`, `test_eval_story.py` (সংখ্যা/আকার)।
`apps/web/node_modules` ও `.next` zip-এ নেই।

## Phase 12 — Voice ও Sound v2: প্রথম অংশ (২০২৬-১২-০৬)

আপডেট প্ল্যান v2.3-এর Phase 12। **এটি Phase 12-এর সম্পূর্ণ শেষ নয়, প্রথম অংশ:** যা কোডে বানানো ও ফোন-মাপের browser-এ চালিয়ে দেখা যায়, সেটুকু। যা আসল voice শুনে বা আসল CC0 track শুনে ঠিক হবে, সেটি বাকি। নিয়ম মানা হয়েছে: বিদ্যমান কাঠামো, নতুন কাজ নতুন ফাইলে (পুরোনো ফাইলে ছোট নির্দিষ্ট বদল, নিচে তালিকা), শুধু Phase 12-এর কাজ।

### সারাংশ: কী চালানো হয়েছে, কী হয়নি

| ধাপ | অবস্থা | প্রমাণ |
| --- | --- | --- |
| 12.1 বলার লেখা (সংখ্যা, সময়, শতাংশ, ইংরেজি শব্দ, markdown) | **সম্পন্ন (কোডে)** | `voice_engine/{numbers_bn,speech,pronunciation}.py`; দেখানোর লেখা ও বলার লেখা আলাদা: subtitle-এ আপনার লেখাই থাকে |
| 12.1 Pronunciation dictionary (সম্পাদনযোগ্য) | **সম্পন্ন** | `models/pronunciation.bn.json` (৬টি বীজ শব্দ); Voice অংশে সম্পাদনা (শব্দ যোগ/মোছা/সেভ); API `GET/PUT /api/voice/pronunciation` |
| 12.1 ইংরেজি শব্দের নীতি | **সম্পন্ন** | `phonetic` (ডিফল্ট, অভিধান) বা `as_is`; অভিধানে না-থাকা শব্দ চুপচাপ অনুমান নয়, লাইনে চিহ্ন |
| 12.2 Local TTS bake-off ও Voice test (আপনার ১-৫ নম্বর, `verified`) | **করা হয়নি** | আসল voice ছাড়া অর্থহীন; শুধু benchmark টুল হালনাগাদ (নিচে) |
| 12.2 Indic Parler-TTS / IndicF5 adapter | **করা হয়নি (ইচ্ছাকৃত)** | Piper/MMS-এর ফল আসার আগে বড় model-এর adapter লেখা অনুমান-ভিত্তিক হতো |
| 12.3 Voice cast: আলাদা কণ্ঠ বাছা | **আগে থেকেই ছিল (Phase 7)**; স্বয়ংক্রিয় প্রস্তাব **করা হয়নি** | নিচে কারণ |
| 12.4 Audio QA gate (প্রতি লাইনে) | **সম্পন্ন (কোডে), আসল voice-এ মাপা হয়নি** | `voice_engine/qa.py`; fail হলে একবার স্বয়ংক্রিয় আবার; লাল চিহ্ন; render সতর্কতা |
| 12.5 ছন্দ | **আংশিক** | `?`-এর পর +০.১০ s, `...`-এর পর +০.২৫ s। **করা হয়নি:** অনুচ্ছেদ-শেষে দীর্ঘ বিরতি (আগের `pause_after`-ই আছে), `...`-এ ফিকে হওয়া (fade) |
| 12.6 Music: শুধু CC0, প্রমাণসহ | **ব্যবস্থা সম্পন্ন; কোনো track নেই** | `asset_manifest.py`, `scripts/fetch_assets.py`, `assets/sources.json` (খালি), `manifest.json` |
| 12.7 SFX | **আংশিক** | রেকর্ড ও download-টুল আছে। **Scene-এর `sfx[]` থেকে ভিডিওতে বসানো হয়নি** |
| 12.8 Subtitle: ডিফল্ট বন্ধ, SRT সবসময় | **সম্পন্ন** | ডিফল্ট `off`; render-এ `captions.srt` সবসময়; test আছে |
| 12.8 শব্দ ধরে highlight | **সম্পন্ন (অক্ষর-অনুপাতে অনুমান)**, ডিফল্ট বন্ধ | libass-এ বাংলা ফ্রেম আমি দেখেছি: যুক্তাক্ষর ঠিক, শব্দ সোনালি হচ্ছে। Forced alignment নেই |
| 12.8 Safe zone (নিচের ~20%) | **বদলানো হয়নি** | বর্তমান নিচের মার্জিন ১৫%, প্ল্যানের ~২০%। আপনি চাইলে বদলাব |
| Loudness -14 LUFS (R9) | **করা হয়নি** | এটি ১৩.৭-এর সঙ্গে: চূড়ান্ত mix মেপে |

### সবচেয়ে গুরুত্বপূর্ণ: কী মাপা বা যাচাই হয়নি

- **আসল কোনো বাংলা voice এই sandbox-এ নেই** (Piper/MMS model নামানো যায় না)। তাই audio QA-র সব সীমা (±৩৫%, নীরবতা ৩৫%/৫৫%, clipping, মাত্রা) আমি **placeholder-এর টোন ও বানানো WAV-এ** পরীক্ষা করেছি, আসল কণ্ঠে নয়। আসল voice-এ ভুল সতর্কতা বা মিস হতে পারে। বাংলার ডিফল্ট গতি ১৩ অক্ষর/সেকেন্ড **আমার অনুমান**, মাপা নয়।
- **বাংলা সংখ্যার শব্দ-তালিকা আমি লিখেছি, কোনো বাংলাভাষী যাচাই করেননি।** ১ থেকে ৯৯-এর প্রতিটির আলাদা শব্দ (`numbers_bn.py`); বানান-ভেদ (ঊনত্রিশ/উনত্রিশ) থাকতে পারে, উচ্চারণ একই। কানে ভুল লাগলে ওই ফাইলে বদলাতে হবে। আপনি ২-৩টি সংখ্যা (যেমন ২৯, ৫৯, ৮৯, ২০২৬) একবার পড়ে দেখুন।
- **ছন্দের ০.১০/০.২৫ s কানে শোনা নয়।**
- **Browser-এ যাচাই:** ফোনের মাপে (390x844) headless Chromium-এ Voice পাতা খুলে: "Said as", "Check this line", ইংরেজি-শব্দ ড্রপডাউন (`as_is` ও ফেরা), অভিধান খোলা, নতুন শব্দ যোগ ও সেভ, সেভের পর শুধু প্রভাবিত লাইন "Outdated" হওয়া: সব চলেছে, **console/page error ০টি**। আসল ফোনে নয়।
- **`npm run build` এখানে চলেনি** (Google Fonts-এ পৌঁছানো যায় না); `tsc --noEmit` পাস। CI-তে দেখুন।
- **Music/SFX-এর তালিকা (`sources.json`) খালি।** web search-এ কয়েকটি CC0 পাতা পেয়েছি, কিন্তু প্রতিটির সরাসরি download-ঠিকানা ও licence-পাতা আমি যাচাই করতে পারিনি (এক ফলে এমনও লেখা ছিল, কোনো track-এর পাতায় CC0 লেখা, অথচ ডাউনলোড-করা ফাইলের readme-তে আলাদা licence)। অযাচাই ঠিকানা তালিকায় বসালে ভুল licence ঢোকার ঝুঁকি, তাই বসাইনি। আপনি পছন্দের track-এর পাতা দিলে বা Codespace-এ web access থাকলে তালিকা বানানো হবে। `fetch_assets.py`-কে আমি `file://` ঠিকানায় পরীক্ষা করেছি, আসল ওয়েবসাইট থেকে নয়।

### 12.3 কেন স্বয়ংক্রিয় কণ্ঠ-প্রস্তাব করা হয়নি
প্ল্যান বলে প্রস্তাব আসবে Story Card-এর `gender`/`age_group` থেকে। কিন্তু সেই দুটি ক্ষেত্র **storyboard-এর চরিত্রে জমানো হয় না** (শুধু চেহারার লেখা বানাতে ব্যবহার হয়, `story_engine/assemble.py`)। চেহারার লেখা থেকে লিঙ্গ অনুমান করা ভুল হতো। পথ: চরিত্রে `gender`/`age_group` জমানো (story schema-র বদল, Phase 10-এর কাঠামোয় হাত)। আপনার অনুমতি পেলে করব। এর জন্য `voices.json`-এ ঐচ্ছিক `gender`/`age` field **আগেই** যোগ হয়েছে।

### Tests

| | আগে (Phase 11) | এখন |
| --- | --- | --- |
| Backend (`pytest`) | 1152 pass | **1241 pass, 0 fail, 0 skip** (46 subtests): ৪ ভাগে চালানো (প্রতিটি ফাইল ঠিক একবার) |
| নতুন test | | `test_voice_phase12.py` (সংখ্যা, বলার লেখা, অভিধান, ছন্দ, hash, audio QA, service, API, subtitle), `test_asset_manifest.py` (manifest ও fetch টুল) + `test_benchmark_tool.py`-এ ১টি, `test_render_service.py`-এ ২টি |
| বদলানো পুরোনো test | | **৬টি জায়গা, প্রতিটি ইচ্ছাকৃত আচরণ-বদলের জন্য:** subtitle ডিফল্ট `off` (`test_timeline.py` ১, `test_render_service.py` ২ জায়গায় `"subtitles": "burned"` স্পষ্ট করা); music-ফাইল এখন manifest-সহ (`test_render_service.py` ২, `test_project_templates.py` ১: `add_licensed_track` helper দিয়ে)। কোনো test দুর্বল করা হয়নি |
| Web `tsc --noEmit` | পাস | পাস |

### Phase 12-এ যা বদলেছে (আচরণ): আপনার জানা দরকার

- **Subtitle এখন ডিফল্টে বন্ধ** (নতুন project ও template; আগের project-এ সেভ-করা সেটিং অপরিবর্তিত)। তিনটি Template-এর বর্ণনা বদলেছে। "quiet-narration" template-এ আলাদা track (soft) রেখেছি, কারণ সেটি ইচ্ছাকৃত নকশা: চাইলে বন্ধ করুন।
- **`?` বা `...` দিয়ে শেষ হওয়া মাঝের বাক্য আছে এমন লাইন "Outdated" দেখাবে** (ছন্দ বদলেছে)। আবার Generate চাপতে হবে। যেসব লাইনে সংখ্যা/অভিধানের শব্দ আছে সেগুলোও। **বাকি লাইনের hash অপরিবর্তিত।**
- **`assets/music/`-এ আগে নিজে রাখা ফাইল এখন ব্যবহার হবে না**, যতক্ষণ না manifest-এ CC0 রেকর্ড ও আপনার অনুমোদন থাকে (আপনার আগের সিদ্ধান্ত #8: শুধু CC0)। Video অংশে "N audio file(s) in assets/music cannot be used" তালিকা কারণসহ দেখায়। **নিজের গানও এখন যোগ করা যায় না** (রেকর্ডে শুধু CC0/public domain)। অন্যরকম চাইলে বলুন।
- Markdown চিহ্ন (`*`, `` ` ``, `#`, `_`) লাইনের লেখা থেকে এখন সরে যায় (subtitle-এও)।
- `models/pronunciation.bn.json` এখন repo-তে (`.gitignore`-এ ছাড়), যাতে আপনার সংশোধন commit হয়।
- নতুন ঐচ্ছিক `voices.json` field: `chars_per_second`, `gender`, `age`। `python -m tools.benchmark_tts` এখন voice-কে **বলার লেখা** দেয় (golden "রাত ২টা" সত্যিই "রাত দুইটা" হয়ে যায়) এবং রিপোর্টে মধ্যমা গতি লেখে; সেটি `chars_per_second`-এ বসাতে হবে।

### আপনার করণীয়

1. Codespace-এ নতুন zip খুলে **Voice অংশে "English words in Bengali text" ও "Pronunciation dictionary"** দেখুন; আপনার গল্পের ইংরেজি শব্দ যোগ করুন।
2. **Local TTS bake-off (9.9) চালান** (`python -m tools.benchmark_tts --voice <id> --set golden`) ও ফল জানান। এতে এখন `Letters/s` আছে। এই ফল ছাড়া QA-র গতির সীমা আর voice-test/`verified` ধাপ ঠিক হবে না।
3. **সংখ্যার শব্দ** কানে শুনুন (২৯, ৫৯, ৮৯, ২০২৬, ২:৩০)।
4. **সিদ্ধান্ত:** (ক) চরিত্রে `gender`/`age_group` জমানো (12.3-এর প্রস্তাবের জন্য)? (খ) আঁকা subtitle-এর নিচের safe zone ১৫% থেকে ২০%? (গ) নিজের গান ব্যবহারের পথ রাখব, নাকি CC0 ছাড়া কিছু নয়? (ঘ) পরের অংশে কোনটি আগে: Voice test (১-৫ নম্বর), SFX বসানো, নাকি loudness?
5. CC0 track চাইলে পছন্দের পাতা পাঠান বা Codespace-এ আমাকে web-সহ চালান; তারপর `fetch_assets.py` ও `--approve`।

### নতুন বা বদলানো ফাইল (Phase 11 zip-এর তুলনায়)

নতুন: `apps/api/app/voice_engine/{numbers_bn,speech,pronunciation,qa}.py`, `apps/api/app/render_engine/asset_manifest.py`, `scripts/fetch_assets.py`, `assets/sources.json`, `assets/music/manifest.json`, `assets/sfx/{manifest.json,README.md}`, `models/pronunciation.bn.json`, `apps/web/src/components/speech-panel.tsx`, `apps/api/tests/{test_voice_phase12,test_asset_manifest}.py`।
বদলানো (ছোট, নির্দিষ্ট): `voice_engine/{synth,planner,service,text,subtitles}.py` (বলার লেখা, ছন্দ, QA, hash), `tts/{base,registry}.py` (ঐচ্ছিক field), `repositories/{audio,voice_settings}.py` (`qa_json` কলাম; settings এখন মুছে ফেলার বদলে মেলানো: emotion model আর english_words একসঙ্গে থাকে), `database.py` (কলাম যোগ), `routers/{voice,render}.py`, `schemas/{voice,render}.py`, `render_engine/{service,captions,pipeline}.py`, `timeline_engine/{settings,timeline}.py`, `project_templates.py` (বর্ণনা), `apps/api/tools/benchmark_tts.py`, `apps/web` (`voice-studio`, `render-studio`, `lib/api.ts`, `types/{voice,render}.ts`), `.gitignore`, `.env.example`, `docs/voice-engine.md`, `assets/music/README.md`।
`apps/web/node_modules` ও `.next` zip-এ নেই।

### Mutation যাচাই (test সত্যিই ভুল ধরে কি না)
Phase 12-এর ১৫টি গুরুত্বপূর্ণ আচরণ আলাদা কপিতে ইচ্ছে করে ভেঙে test চালিয়েছি: QA-র গতি-সীমা, স্বয়ংক্রিয় পুনরাবৃত্তি, credit-খরচের voice-এ পুনরাবৃত্তি নিষেধ, hash-এ বলার লেখা, ঘড়ির সময় পড়া, প্রশ্নের বিরতি, manifest-এর SHA-256 ও অনুমোদন ও licence যাচাই, subtitle ডিফল্ট, অজানা ইংরেজি শব্দের চিহ্ন, highlight-এর সময়-যোগফল, settings একে অপরকে মোছা, render সতর্কতা, অভিধানের শব্দ-সীমা। **শেষে ১৫টিই ধরা পড়েছে।** তবে প্রথম চালনায় ২টি ধরা পড়েনি: (১) settings-মোছার test-এ সেভের ক্রম এমন ছিল যে ভাঙনটা ঢাকা পড়ত; (২) render সতর্কতার কোনো test-ই ছিল না। দুটোই এখন test-সহ ঠিক করা, নতুন করে চালিয়ে ধরা পড়েছে। (আমার প্রথম mutation-চালনা একটি কপির ভুলে সব "ধরা পড়েছে" দেখাচ্ছিল, তা বুঝে বাতিল করে আবার চালিয়েছি।)

### যেভাবে সম্পূর্ণ suite চালানো হয়েছে
`pytest tests`-এর একটানা চালনা sandbox-এ মাঝপথে থেমে যাচ্ছিল (ফল সংগ্রহ হয়নি), তাই ৭০টি test-ফাইল চার ভাগে ভাগ করে প্রতিটি আলাদা চালিয়েছি: 335 + 289 + 306 + 311 = 1241 পাস। CI (Phase 9.6) একটানা চালাবে; সেখানে ফল দেখুন।


---

## Phase 12 (দ্বিতীয় অংশ: সমাপ্তি) ও Phase 13 (প্রথম অংশ), ৭ ডিসেম্বর ২০২৬

আপনার সিদ্ধান্ত: (১) চরিত্রে `gender`/`age_group` জমানো হবে; (২) safe zone: আমার বিবেচনায়; (৩) **শুধু CC0**, নিজের গান নয়; (৪) Voice test, SFX বসানো ও loudness **তিনটিই**। সঙ্গে: Phase 12 শেষ করে Phase 13 শুরু।

**Safe zone আমি ২০% করেছি (শুধু ৯:১৬ ছবিতে)।** কারণ: Shorts/Reels-এর নিচের অংশে বোতাম, ক্যাপশন ও চ্যানেলের নাম ওঠে, প্ল্যানও ~২০% বলে। চরিত্রের পা ছবির ৭২%-এ (`canvas.py`), আর দুই লাইনের subtitle-এর ওপরটা প্রায় ৭৩%-এ পড়ে, অর্থাৎ পায়ের ঠিক নিচে। **৯:১৬ preview (৩৬০x৬৪০) render করে frame চোখে দেখেছি:** দুই লাইনের subtitle পায়ের নিচে, নিচে প্রায় ২০% ফাঁকা। ১০৮০x১৯২০ মানে চোখে দেখিনি (অনুপাত একই, তাই একই হওয়ার কথা)। ঠেকলে পা সরিয়ে দেওয়া যাবে। চওড়া ও চৌকো ছবিতে বদলাইনি।

### Phase 12: অবস্থা (আগের তালিকার যেগুলো বদলেছে)

| কাজ | আগে | এখন |
| --- | --- | --- |
| 12.3 চরিত্রে gender/age জমানো ও কণ্ঠ-প্রস্তাব | করা হয়নি | **সম্পন্ন** |
| 12.2 Voice test (তিন লাইন বাজিয়ে ১-৫ নম্বর, ≥৪ = `verified`) | করা হয়নি | **সম্পন্ন (কোড, API, UI); আসল voice-এ আপনার শোনা বাকি** |
| 12.7 SFX বসানো (scene-এর `sfx[]` থেকে ভিডিওতে) | আংশিক | **সম্পন্ন (ব্যবস্থা); আসল CC0 ফাইল নেই** |
| Loudness -14 LUFS ±1, true peak ≤ -1 dBTP (R9) | করা হয়নি | **সম্পন্ন, মেপে** |
| 12.8 Safe zone ২০% | বদলানো হয়নি | **সম্পন্ন (৯:১৬)** |
| 12.2 Indic Parler-TTS / IndicF5 adapter | করা হয়নি (ইচ্ছাকৃত) | **এখনও না**: Piper/MMS-এর ফল আসেনি |
| 12.5 অনুচ্ছেদ-শেষে দীর্ঘ বিরতি, `...`-এ fade | করা হয়নি | **এখনও না** |
| 12.6 Music: আসল CC0 track | track নেই | **এখনও নেই** (`sources.json` খালি) |

**১. চরিত্রে gender/age (12.3):** `Character`-এ `gender` (`male`/`female`/`unknown`) ও `age_group` (`child`/`teen`/`adult`/`elder`/`unknown`)। Story Card যা বলেছে তাই জমা হয়; **না বললে `unknown`, চেহারার লেখা থেকে অনুমান নয়।** আগের storyboard `unknown` পড়ে (test আছে)। Storyboard-এর Characters অংশে দুটি ড্রপডাউন। Voice অংশে **Suggest voices**: শুধু চরিত্রের gender/age আর `voices.json`-এর gender/age মেলায়; বেশি সংলাপের চরিত্র আগে বাছে; আলাদা চরিত্র আলাদা voice পায় ও narrator-এর voice এড়ানো হয় (voice কম পড়লে শেয়ার হয় ও লেখা থাকে)। **প্রস্তাব সেভ হয় না**; "Use this voice" বা "Use all suggestions" চাপলে তবেই।
- **জরুরি: `models/voices.json`-এ এখন কোনো voice নেই** (তালিকা খালি, আপনি নিজে যোগ করেন)। প্রস্তাব কাজ করতে প্রতিটি voice-এ `"gender": "female"|"male"` (ও ঐচ্ছিক `"age"`) লিখতে হবে। না লিখলে প্রস্তাবে স্পষ্ট লেখা আসে "No voice has its gender set", কিছু অনুমান হয় না।

**২. Voice test (12.2):** Voice অংশে "Test a voice": তিনটি লাইন (প্রশ্ন, সংখ্যা, লম্বা বাক্য; বাংলা ও ইংরেজি দুই সেট), তৈরি করে বাজানো, ১-৫ নম্বর ও ঐচ্ছিক নোট। **৪ বা বেশি হলে `verified`** (`verified_by: "listening test"`; `voices.json`-এর `"verified": true`-ও চলে, তখন `"config"`)।
- না শুনে নম্বর দেওয়া যায় না (তিন লাইন তৈরি না থাকলে ৪০৯)। Placeholder টোন কখনো `verified` হয় না।
- নম্বর voice-এর কনফিগের ছাপসহ (engine, model, speaker...) জমা থাকে: **model বদলালে পুরোনো নম্বর আর গোনা হয় না**, নমুনাও পুরোনো হয়ে যায়।
- ElevenLabs-এর মতো credit-খরচের voice-এ test নিশ্চিত না করলে চলে না ("Spend the credits...")।
- নতুন টেবিল `voice_ratings` (`CREATE TABLE IF NOT EXISTS`, আগের database-এ নিরাপদ)।
- Voice test **synchronous** (তিনটি ছোট লাইন)। খুব ধীর local model (যেমন বড় Parler-TTS) হলে এটি অনেকক্ষণ আটকাতে পারে; আসল model-এ সময় মাপা হয়নি।

**৩. SFX বসানো (12.7):** Video অংশে "Sound effects" (ডিফল্ট **বন্ধ**) ও "Effects volume"। চালালে প্রতি scene-এর `sfx[]`-এর শব্দ বসে, **শুধু অনুমোদিত CC0 ফাইল থেকে**। `manifest.json`-এর রেকর্ডে `"sfx": "door"` লিখে বলা থাকে ফাইলটি কোন শব্দের।
- চলমান শব্দ (রাতের পরিবেশ, ট্রাফিক, ভিড়ের গুঞ্জন, বাতাস, বৃষ্টি, ঘড়ির টিকটিক, পায়ের শব্দ, কিবোর্ড): scene-জুড়ে লুপ; পরপর scene-এ একই শব্দ জুড়ে যায়। একবারের শব্দ (দরজা, ফোনের কম্পন, হাসি): scene শুরুর ০.৩৫ s পরে; `whoosh` cut-এর ঠিক আগে।
- **যে শব্দের অনুমোদিত ফাইল নেই, সেটি চুপচাপ বাদ যায় না**: render সতর্কতায় scene ও কারণসহ আসে।
- প্রতিটি ফাইল আগে একই গড় মাত্রায় আনা হয়; Voice-এর ওপর হালকা ducking। নীরব/পড়া-না-যাওয়া ফাইল ত্রুটি।
- Package-এ ফাইল যায় ও যাচাই হয় (ফাইল হারালে বা সময় ভুল হলে); GitHub render একই পথ। ফাইল বদলালে render hash বদলায়। **সেটিং বন্ধ থাকলে timeline ও hash আগের মতোই** (test আছে)।
- **এই sandbox-এ আসল কোনো SFX ফাইল ছিল না।** পুরো ব্যবস্থা কৃত্রিম টোন-ফাইল দিয়ে পরীক্ষিত (সময়মতো বসা, লুপ, মাত্রা-সমতা, ducking, package, পুরো render)। **আসল শব্দ কানে শোনা হয়নি।**

**৪. Loudness (R9):** চূড়ান্ত mix: একটি gain, 4x oversample-করা limiter, তারপর ফাইলটি **মেপে** gain/ceiling শুধরে আবার (সর্বোচ্চ ৪ বার; gain সীমায় ঠেকলে বা কিছু বদলাবে না বুঝলে আগেই থামে)। লক্ষ্যে না পৌঁছলে (অতি ক্ষীণ বা অতি ধারালো শব্দ) **সবচেয়ে কাছেরটি রাখা হয় ও সতর্কতা আসে**; চুপচাপ পাস নয়। নীরব mix বাড়ানো হয় না, বলা হয়।
- **মাপা ফল, যা নকশা বদলেছে:** AAC encode করলে true peak **০.৮-১.৩ dB বাড়ে** (দুটি কৃত্রিম ধারালো সংকেতে: WAV-এ -২.১ dBTP, ১২৮k AAC-এ -০.৭৫)। তাই mix-কে লক্ষ্যের ১.৫ dB নিচে (-২.৫ dBTP) রাখা হয় (`AAC_HEADROOM_DB`); এরপর ১২৮k ও ১৯২k AAC-এ ফাইল ≤ -১.৬ dBTP পড়েছে (test আছে)। **আসল কণ্ঠে এই ০.৮-১.৩ dB-র সংখ্যা মাপা হয়নি;** সে জন্যই শেষে ভিডিও-ফাইলের শব্দ আবার মাপা হয় (নিচে QA)।
- প্রভাব: **সব নতুন render আগের চেয়ে জোরে শোনাবে** (আগে -১৬ LUFS, plain gain)। আগের তৈরি ভিডিও নিজে থেকে "outdated" দেখাবে না; আবার "Make the video" চাপলে নতুন মাত্রা পাবে।

### Phase 13 (প্রথম অংশ)

| কাজ | অবস্থা |
| --- | --- |
| 13.7 Auto QA রিপোর্ট | **সম্পন্ন** |
| 13.6 Render সময় মাপা | **আংশিক:** এই sandbox-এ মাপা; GitHub-এ নয় |
| 13.1 Idle নড়াচড়া সবসময় চালু; চলমান-frame মাপা | **মাপা সম্পন্ন; নতুন নড়াচড়া (প্রবেশ/প্রস্থান, বসা, মাথা ঘোরানো) করা হয়নি** |
| 13.0 Remotion renderer | **শুরু হয়নি** (নিচে কারণ) |
| 13.2 Emotion effect, 13.3 Overlay, 13.4 Transition+SFX, 13.5 Hook/ending | **শুরু হয়নি** |

**13.7 Auto QA:** প্রতি render-এর শেষে `render_engine/qa.py` **তৈরি ফাইলটিই** পরীক্ষা করে:
- **format** (মাপ, fps, h264/aac), **duration**, **loudness** (encode-এর পরের ফাইলে মাপা), **motion** (কত % frame আগেরটি থেকে আলাদা; লক্ষ্য ≥ ৯০%), **frames** (৮টি নমুনা: সব-কালো, সব-সাদা বা সমতল নয়), **captions** (আঁকা subtitle হলে cue-র সময়ে নিচের অংশে অক্ষরের pixel আছে কি না)।
- **Render আটকায় না।** ব্যর্থ check সতর্কতা হয়ে `render.log`-এ ও Video অংশের "Automatic checks"-এ আসে। যা করা গেল না তা "not checked" (skipped), পাস গোনা হয় না। GitHub render-এও একই (ফল `result.json`-এ)।
- Test: ভালো ও খারাপ ছোট ভিডিও বানিয়ে (স্থির, অর্ধেক স্থির, সব-কালো/সাদা, ভুল মাপ, অতি জোরালো শব্দ, আঁকা/না-আঁকা caption, ffprobe নেই, ভাঙা ফাইল)।
- **সীমা (সৎভাবে):** (ক) Motion-এ camera-drift ও চরিত্রের idle (শ্বাস, পিটপিট) **আলাদা করে গোনা হয় না**; আসল নমুনা render-এ ১০০% চলমান, কিন্তু সেটা মূলত camera-drift। (খ) Caption-পরীক্ষা **উজ্জ্বল পটভূমিতে ফাঁকি খেতে পারে** (cue-হীন মুহূর্ত পেলে তার সঙ্গে তুলনা করে সেই ঝুঁকি কমানো, কিন্তু সব ভিডিওতে তা থাকে না)। (গ) নমুনা frame-এ "ছবি আছে" দেখে, ছবি সুন্দর কি না নয়।

**13.6 মাপা সংখ্যা (এই sandbox, ১ CPU):** ১১.২ সেকেন্ডের ১৯২০x১০৮০, ৩০ fps, `final` মান: **৬২.৩ সেকেন্ড** (প্রায় ৫.৬ সেকেন্ড প্রতি ভিডিও-সেকেন্ড; এর মধ্যে QA ও contact sheet)। QA একা ৩০ সেকেন্ডের ১০৮০x১৯২০@৩০ ভিডিওতে **৮.৪ সেকেন্ড** (প্রতি ভিডিও-সেকেন্ডে ~০.২৮)। **GitHub runner-এর আসল সময় ও minutes এখনও মাপা নয়।**

**13.0 Remotion renderer শুরু করিনি:** শর্ত ছিল 9.8 spike GitHub-এ পাস করা। সেই ফল এখনও আসেনি (আগের অংশেও লেখা), তাই asset-এর ফরম্যাট Python SVG-ই আছে। অনুমানে renderer লিখলে ভুল ভিত্তিতে বড় কাজ হতো। FFmpeg পথেই Phase 13 চলছে।

### Tests

| | আগে (Phase 12 প্রথম অংশ) | এখন |
| --- | --- | --- |
| Backend (`pytest`) | 1241 pass | **1316 pass, 0 fail, 0 skip** (পাঁচ ভাগে চালানো: ৩০৫ + ৩১৩ + ৩১৬ + ৩১৩ + ৬৯; প্রতিটি ফাইল ঠিক একবার) |
| নতুন test (+৭৫) | | `test_voice_phase12b.py` (২৭: gender/age, প্রস্তাব, voice test, API), `test_sfx_loudness.py` (৩৪: বসানো, effects bed, loudness, service, পুরো render), `test_render_qa.py` (১২), `test_asset_manifest.py`-এ ২ |
| বদলানো পুরোনো test | | **৪ জায়গা, সবই safe zone ১৫%→২০%-র ইচ্ছাকৃত বদলে:** `test_render_fonts_captions.py` (৩টি সংখ্যা: ০.১৪→০.১৯, ০.১৫→০.২০, ASS মার্জিন ২৮৮→৩৮৪), `test_bundled_assets.py` (আঁকা subtitle-এর অংশ ৭৮-৮৮% থেকে ৭০-৮২%)। সহায়ক: `render_fixtures.py`-এ `sfx_dir` ও `add_licensed_track(sfx=...)`। কোনো test দুর্বল করা হয়নি |
| Web `tsc --noEmit` | পাস | পাস |
| Browser (৩৯০x৮৪৪ headless Chromium) | | চরিত্রে gender/age বসিয়ে সেভ → Suggest voices → Use all suggestions → Voice test (তিন লাইন তৈরি, ৪ নম্বর, "verified") → Sound effects চালু: সব চলেছে, **console/page error ০টি**। ৪টি screenshot চোখে দেখেছি (চরিত্র-editor, কণ্ঠ-প্রস্তাব, voice test, SFX)। আসল ফোনে নয় |

**Mutation যাচাই:** ৭টি আচরণ ইচ্ছে করে ভেঙে (প্রস্তাবে gender-মেলানো, `verified` সীমা ৪→৩, একবারের শব্দের দেরি, motion-সীমা, AAC headroom, "না শুনে নম্বর নয়" নিয়ম, effects-মাত্রা সমতা) নতুন test চালিয়েছি: **৭টিই ধরা পড়েছে**, তারপর কোড আগের অবস্থায় ফিরিয়ে আবার সব পাস দেখেছি।

**টেস্ট লেখার সময় যা ধরা পড়েছিল ও ঠিক হয়েছে (সবই নতুন কোডে):** (১) নীরব SFX ফাইল -৯১ dB হিসেবে আসে, `-inf` নয়: প্রথমে নীরব ধরা পড়ছিল না। (২) gain সীমায় ঠেকলে loudness-loop একই pass বারবার চালানোর সম্ভাবনা ছিল (লেখার সময় যুক্তি দেখে ধরেছি): এখন থেমে যায়, test আছে। (৩) caption-পরীক্ষা ছবি ছোট করে দেখলে সরু অক্ষর হারাত: এখন ৭২০ পিক্সেলের নিচে নামে না।

### যা মাপা বা যাচাই হয়নি (গুরুত্বপূর্ণ)

- **আসল কোনো বাংলা voice, আসল SFX বা আসল music এই sandbox-এ নেই।** Voice test, SFX ও loudness কৃত্রিম সংকেত ও placeholder-engine দিয়ে পরীক্ষিত। আসল Piper voice-এ Voice test চালানো, শুনে নম্বর দেওয়া আপনার কাজ।
- Loudness আসল কণ্ঠে মাপা হয়নি। AAC-র ০.৮-১.৩ dB বৃদ্ধি দুটি কৃত্রিম সংকেতে মাপা।
- `npm run build` এখানে চলেনি; `next dev` দিয়ে ব্রাউজারে চালিয়েছি।
- GitHub Actions-এ Phase 12-13-এর কিছুই চালানো হয়নি।
- Voice-test-এ `piper`-নামের engine-এর বদলে placeholder-engine বসিয়ে UI/API পরীক্ষা (আসল Piper model নেই)।

### আপনার করণীয়

1. **`models/voices.json`-এ আপনার voice-গুলোতে `"gender"` (ও `"age"`) লিখুন**, নইলে কণ্ঠ-প্রস্তাব কিছু বলতে পারবে না।
2. Codespace-এ নতুন zip খুলে **Voice অংশে "Test a voice"** দিয়ে আসল voice শুনে ১-৫ দিন (আপনার ≥৪ ছাড়া কোনো local voice `verified` হবে না)।
3. **GitHub-এ একটি render চালান** ও জানান: Video অংশের "Automatic checks" ও loudness লাইন কী দেখাল, আর Actions-এ কত সময় লাগল। (Remotion spike 9.8-ও এখনও বাকি, নইলে 13.0 আটকে আছে।)
4. CC0 SFX/music চাইলে পছন্দের পাতা পাঠান বা Codespace-এ web access দিন; `assets/sources.json`-এ SFX-এর রেকর্ডে `"sfx": "<id>"` লাগবে। তারপর `fetch_assets.py` ও `--approve`।
5. সিদ্ধান্ত লাগবে: **পরের ধাপে কোনটি আগে** (ক) 13.1-এর নতুন নড়াচড়া (প্রবেশ/প্রস্থান, বসা, মাথা ঘোরানো), (খ) 13.2-13.3 (emotion effect, overlay), (গ) 12.5-এর বাকি ছন্দ ও Parler-TTS adapter (bake-off-এর ফলের পর), (ঘ) 9.8 spike-এর ফল এলে 13.0।

### নতুন বা বদলানো ফাইল (Phase 12 প্রথম অংশের zip-এর তুলনায়)

নতুন: `apps/api/app/voice_engine/{cast_suggest,voice_test}.py`, `apps/api/app/repositories/voice_ratings.py`, `apps/api/app/timeline_engine/effects.py`, `apps/api/app/render_engine/{effects_bed,qa}.py`, `apps/web/src/components/voice-test-panel.tsx`, `apps/api/tests/{test_voice_phase12b,test_sfx_loudness,test_render_qa}.py`।
বদলানো (ছোট, নির্দিষ্ট): `schemas/{story,voice,render}.py` (Character-এ ২ ক্ষেত্র; voice, test, QA, loudness, settings), `story_engine/assemble.py`, `voice_engine/service.py`, `routers/{voice,render}.py`, `database.py` (`voice_ratings`), `config.py` (`SFX_DIR`), `render_engine/{audio,captions,asset_manifest,pipeline,service,package,github_runner,github_remote}.py`, `timeline_engine/{settings,timeline}.py`, `scripts/fetch_assets.py` (`sfx` ক্ষেত্র), `apps/web` (`character-editor`, `voice-studio`, `render-studio`, `lib/api.ts`, `types/{story,voice,render}.ts`), `.env.example`, `docs/{voice-engine,render-engine}.md`, `assets/sfx/README.md`, `tests/{render_fixtures,test_render_fonts_captions,test_bundled_assets,test_asset_manifest}.py`।
`apps/web/node_modules` ও `.next` zip-এ নেই।

## Phase 13 (সমাপ্তি) ও Phase 14 (প্রথম অংশ), ৯ ডিসেম্বর ২০২৬

আপনার নির্দেশ: Progress.md দেখে Phase 13 শেষ করা, তারপর Phase 14 শুরু। আগের অংশের শেষে ৪টি পথের মধ্যে (ক) 13.1-এর নতুন নড়াচড়া ও (খ) 13.2-13.3 আমি করেছি, কারণ (ঘ) 13.0 এখনও 9.8-এর ফলের জন্য আটকে, আর (গ) bake-off-এর শোনা ফল ছাড়া হয় না। 13.4 ও 13.5-ও করেছি, কারণ Phase 13 সেগুলো ছাড়া শেষ হয় না।

### Phase 13: যা এখন আছে

**সব কিছু একটি সেটিং `polish`-এর নিচে (ডিফল্ট চালু)।** বন্ধ করলে Phase 12-এর ছবি ও timeline হুবহু, কোনো চিহ্ন থাকে না। বিস্তারিত ও সংখ্যা: `docs/render-engine.md`, "Polish (Phase 13)"।

| কাজ | কী হলো |
| --- | --- |
| 13.1 নড়াচড়া | নতুন চরিত্র পাশ থেকে হেঁটে আসে, যে পরের scene-এ নেই সে বেরিয়ে যায় (walk clip); বসা চরিত্র হাঁটে না, বসার সময় সামান্য নেমে স্থির হয়; নীরব চরিত্রের মাথা মাঝেমধ্যে ≤7° কাত হয় |
| 13.2 emotion | sad: রং ধীরে ফিকে; hopeful: উষ্ণ আলো বাড়ে; tense: vignette স্পন্দিত; fearful: camera-র সামান্য কাঁপুনি |
| 13.3 overlay | `?`/`!`-এ শেষ হওয়া সংলাপে বক্তার ওপর speech bubble, narration-এ মূল চরিত্রের ওপর thought bubble (**ভেতরে শুধু চিহ্ন, লেখা নয়**); **Title card** (ডিফল্ট বন্ধ) ও **Closing message** (আপনার নিজের ≤160 অক্ষর), libass-এ আঁকা, তাই বাংলা যুক্তাক্ষর ঠিক |
| 13.4 transition | নতুন `whip`, `zoom`, `flash`; `whip`/`zoom`-এ কাটার ঠিক আগে `whoosh` (Sound effects চালু থাকলে; ফাইল না থাকলে রিপোর্ট)। **শুধু আপনি বাছতে পারবেন, LLM-এর prompt আগের মতোই** |
| 13.5 hook ও শেষ | প্রথম ছবি ১.২ s-এ কাছ থেকে স্থির হয়, fade-in ০.৫→০.১৫ s; fade-out ০.৯→১.৪ s, শেষ বিরতি ১.০→১.৮ s (Closing message থাকলে ৩.০ s) |

**Phase 13-এর সময় ধরা পড়া একটি আসল ত্রুটি:** আসল preview render-এ Auto QA-র `frames` check ব্যর্থ হলো। FFmpeg-এর নিজের `zoomin` transition-এর মাঝের frame প্রায় সাদা ও সমতল (contrast ০.০)। আমি frame বের করে চোখে দেখে নিশ্চিত হয়েছি, তারপর নিজের zoom-through expression লিখেছি (`frames.zoom_through_expr()`); এখন মাঝের frame-এ contrast আছে, আর একটি test **প্রতিটি transition-এর** মাঝের frame মাপে। পুনরায় render: QA সব পাস, motion ১০০%।

### Phase 14 (প্রথম অংশ)

1. **Scene যোগ, মোছা, ক্রম বদল** (Phase 4-এ বাদ যাওয়া কাজ), API ও UI দুটোই: প্রতিটি scene-কার্ডে Move up / Move down / Add a scene after this / Delete scene (দুই ধাপে)। Scene-id চিরস্থায়ী, তাই voice ও ছবির বাছাই scene-এর সঙ্গে যায়। নতুন scene-এর কথা আপনার নিজের; সে আগের scene-এর জায়গা, চরিত্র ও tag ধরে শুরু করে। `docs/story-engine.md`-এ বিস্তারিত।
2. **একটি গুরুত্বপূর্ণ আবিষ্কার:** approve gate-এর একটি নিয়ম বলত "scene id অবশ্যই scene-001, 002, ... ক্রমে", তাই মাঝের scene মুছলে বা সরালে storyboard কখনোই পরিষ্কার হতো না। এই কারণেই Phase 4-এ কাজটা বাদ গিয়েছিল। নিয়মটি **শুধু gate থেকে** তুলেছি (`scene_problems(ordered_ids=False)`); LLM-এর উত্তরে এখনও ক্রমিক id লাগে। **Coverage যাচাই অক্ষত:** scene মুছলে "storyboard holds only N%", গল্পে নেই এমন কথা যোগ করলে "text that are not in the story", ক্রম বদলালে "line(s) ... in a different order" দেখায়। আপনি জেনেশুনে "approve anyway" করতে পারেন।
3. **Wizard stepper** (Story, Storyboard, Voice, Visuals, Video): প্রতিটিতে অবস্থা-বিন্দু (done / ready / needs you / working / next / locked) ও এক লাইনে "এরপর কী" বা "কেন বন্ধ"। Voice ও Video approve ছাড়া বন্ধ (API-ও তাই করে); Visuals শুধু storyboard চায়। ফোনে সরু হলে পাশে স্ক্রল করে।
4. **একটি পুরোনো ত্রুটি ঠিক:** পাতা problem-তালিকা আবার পড়ত শুধু প্রকল্পের `updated_at` বদলালে, কিন্তু সেটি সেকেন্ডের হিসাবে। এক সেকেন্ডের মধ্যে দুটি বদল (scene সরিয়ে আবার যোগ) করলে পুরোনো তালিকা দেখাত। Browser-এ চালিয়ে ধরা পড়ে; এখন storyboard নিজেই চাবি।

### Tests

| | আগে | এখন |
| --- | --- | --- |
| Backend (`pytest`) | 1316 pass | **1389 pass, 0 fail, 0 skip.** চার ভাগে (প্রতিটি ফাইল ঠিক একবার) ৩৩৯ + ২৯৩ + ৩৪৯ + ৪০৪ = ১৩৮৫; তারপর voice-এর ৪টি test যোগ করে `test_phase14_scenes.py` আলাদা চালিয়েছি (২৫ পাস) |
| নতুন test (+৭৩) | | `test_phase13_polish.py` (৪৮: প্রবেশ/প্রস্থান, bubble, mood, hook, timeline, card, transition, whoosh, package, আসল render), `test_phase14_scenes.py` (২৫: যোগ/মোছা/সরানো, API, gate-এর সততা, **voice scene-এর সঙ্গে টিকে থাকে**) |
| বদলানো পুরোনো test | | `test_timeline.py`-এ ২টি, **ইচ্ছাকৃত:** polish ডিফল্ট চালু, তাই শেষ বিরতি ১.০→১.৮ s (পুরোনো মান `polish=False`-এ আলাদা assert-এ আছে)। কোনো test দুর্বল করা হয়নি |
| Web `tsc --noEmit` | পাস | পাস |
| Browser (৩৯০x৮৪৪ headless Chromium) | | **২৫/২৫ check, console/page error ০টি:** draft-এ ৩টি step বন্ধ; scene সরানো, যোগ, মোছা (gate-এর বার্তাসহ); approve-এর পর কিছু বন্ধ নয়; পাতা পাশে স্ক্রল করে না। Script: `scripts/ui-check/` |

**Mutation যাচাই:** নতুন আচরণের ১০টি ইচ্ছে করে ভেঙে (hook, প্রথম scene-এ প্রবেশ নেই, প্রবেশের দিক, শুধু ভয়ে কাঁপুনি, অনুপস্থিত বক্তার bubble, দ্বিগুণ whoosh, closing card-এর পড়ার সময়, LLM-কে নতুন transition না দেওয়া, ফন্ট না থাকলে card বাদ, ছবিতে hook-এর zoom) test চালিয়েছি। **প্রথমবার ৮/১০ ধরা পড়ল; ২টি ফসকাল** (ছবিতে hook লাগছে কি না, আর ফন্ট ছাড়া card বাদ পড়ছে কি না)। test শক্ত করে ২টিই ধরেছি: এখন **১০/১০**।

**Browser-এ দেখে ধরা ও ঠিক করা (আমার নিজের কোডের ভুল):** (১) বোতামের `aria-label` ("Move scene 1 down") দৃশ্যমান লেখা ("Move down") থেকে আলাদা, তাই screen reader ও voice control-এ নাম মেলে না: এখন "Move down scene 1"। (২) stepper-এর chip-এ "1." আর "Story" দুই লাইনে ভাঙছিল: এখন এক লাইনে। (৩) উপরের `updated_at` ত্রুটি। এ ছাড়া আমার প্রথম screenshot ভুল জায়গার ছিল, চোখে দেখে ধরে আবার নিয়েছি (`docs/images/ui-phase14-*.png`)।

### যা মাপা বা যাচাই হয়নি (গুরুত্বপূর্ণ)

- **Phase 13-এর গ্রহণ-মানদণ্ড "Golden Story থেকে 9:16 ভিডিও, Appendix D ≥ 8/10" যাচাই হয়নি।** আসল বাংলা voice, আসল music ও SFX এখানে নেই, আর ১০-পয়েন্ট চেকলিস্টের অনেকটাই শুনে/দেখে বিচার (hook, কণ্ঠ আলাদা কি না, শেষ স্পষ্ট কি না)। আমি শুধু ৩-scene নমুনা ও G1 storyboard-এ চালিয়েছি।
- **১০৮০x১৯২০-এ polish-করা ভিডিও চোখে দেখিনি।** দেখেছি ৪০৫x৭২০ ও ৬৪০x৩৬০-এর frame (bubble, card, zoom-through, শেষ fade)। অনুপাত একই, তবু আসল মাপে card ও bubble-এর আকার আপনার চোখে দেখা বাকি।
- **GitHub-এ কিছুই চালানো হয়নি।** Render-সময় এই sandbox-এ: ১৩.২ s-এর preview ~১৩ s। GitHub runner-এর সময় ও minutes অজানা।
- **13.0 Remotion শুরু হয়নি:** 9.8 spike-এর ফল (GitHub-এ) এখনও আসেনি। Phase 14-এর "Remotion `<Player>` preview"-ও একই কারণে আটকে।
- **bubble-এর সীমা:** শুধু লাইনের **শেষের** `?`/`!` ধরা হয়; লাইনের মাঝের প্রশ্ন নয়। ভেতরে লেখা নেই, শুধু চিহ্ন। মাথা ঘোরানো আসলে মাথার কাত, সত্যিকারের পাশ-ফেরা নয়। হাঁটা সামনে-মুখী walk clip (পাশ-হাঁটার rig Phase 11.6-এর বড় কাজ, আলাদা)।
- **13.2-এর "রাতের ঘরে জানালার আলো" ও 13.3-এর "ভিড়ের উপর ভাসমান বাক্য" করিনি।** প্রথমটির জন্য জানালার অবস্থান জানা লাগে, দ্বিতীয়টিতে ছবির ভেতরে আপনার লেখা বসাতে হয় (card-এর মতো ফন্ট-পথে করা যায়, তবে নকশা ঠিক করতে হবে)।
- **Hook একটি camera push-in, বিষয়বস্তু নয়।** "প্রথম ৩ সেকেন্ডে প্রশ্ন" আমি বানাইনি, কারণ D1 (LLM কথা লেখে না)। গল্পের প্রথম লাইনই hook হবে।
- **Scene যোগ/সরানো/মোছার পর:** voice test দিয়ে যাচাই করেছি (placeholder voice): সব scene-এর voice বানানোর পর scene যোগ করলে আগেরগুলো `ready` থাকে ও শুধু নতুনটি `pending` (generate চাপলে ঠিক ১টি তৈরি হয়); সরালে সব `ready`, কিছু আবার তৈরি হয় না; মুছলে তার voice যায়, অন্যটি থাকে। **ছবি (visual) ও পুরো render যোগ-করা বা সরানো scene দিয়ে আলাদা করে চালাইনি।** ছবির বাছাই scene-id-র নিচে থাকে এবং মুছলে সরে (test আছে), কিন্তু সেই scene-এর ছবি আঁকা/render আমি দেখিনি।
- Phase 14-এর বাকি: scene-কার্ডে preview thumbnail ও shot তালিকা, "গল্প বনাম scene" diff, ত্রুটি-প্যানেল, shot-দৈর্ঘ্য স্লাইডার, "Vertical short" template ডিফল্ট, সব অংশের ফোন-viewport পর্যালোচনা। **শুরু হয়নি।**
- `npm run build` এখানে চলে না (sandbox-এ Google Fonts নামে না); `tsc` ও `next dev` দিয়ে যাচাই।

### আচরণ বদল: আপনার জানা দরকার

1. **`polish` ডিফল্ট চালু,** তাই Phase 13-এর পরে সব প্রকল্পের render hash বদলায়: আগের ভিডিও "outdated" দেখাবে ও আবার render লাগবে। ভিডিও ~০.৮ s লম্বা (শেষের বিরতি)। না চাইলে Video অংশে "Polish" বন্ধ করুন।
2. `title_card` ও `end_card_text` ডিফল্টে বন্ধ/খালি।
3. Approve gate আর scene-id-র ক্রম চায় না (শুধু gate-এ)।

### আপনার করণীয়

1. **একটি G3 (`my life my rules`) বা G1 ভিডিও আসল voice দিয়ে render করে দেখুন:** hook, bubble, প্রবেশ/প্রস্থান, শেষ fade কেমন লাগল, আর **Appendix D-র ১০টি প্রশ্নে আপনার নম্বর** (লক্ষ্য ≥৮)। এটি ছাড়া Phase 13 "শেষ" বলা যায় না।
2. **GitHub-এ একটি render চালিয়ে** সময় ও minutes জানান; সঙ্গে Remotion spike 9.8-এর ফল।
3. Codespace-এ ফোনে Storyboard-এ scene সরিয়ে/যোগ করে/মুছে দেখুন (`scripts/ui-check/` ল্যাপটপে চালানোর জন্য)।
4. সিদ্ধান্ত লাগবে: **পরের ধাপে কোনটি আগে** (ক) Phase 14-এর বাকি (scene preview-thumbnail ও shot তালিকা, diff, ত্রুটি-প্যানেল), (খ) 13.2-13.3-এর বাকি দুটি (জানালার আলো, ভিড়ের ওপর ভাসমান বাক্য), (গ) 12.5-এর ছন্দ ও Parler-TTS (bake-off-এর পর), (ঘ) 9.8 spike-এর ফল এলে 13.0 ও Remotion `<Player>`।

### নতুন বা বদলানো ফাইল (Phase 13 প্রথম অংশের zip-এর তুলনায়)

নতুন: `apps/api/app/visual_engine/polish.py`, `apps/api/tests/{test_phase13_polish,test_phase14_scenes}.py`, `apps/web/src/lib/steps.ts`, `apps/web/src/components/project-steps.tsx`, `scripts/ui-check/{seed,phase14_check}.py`, `docs/images/ui-phase14-{stepper,scenes}.png`।
বদলানো (ছোট, নির্দিষ্ট): `schemas/{story,render,project}.py` (নতুন transition, polish সেটিং, scene-body), `story_engine/{editing,prompts,scene_builder,gate}.py`, `routers/storyboard.py`, `repositories/visuals.py`, `timeline_engine/{settings,timeline,effects}.py`, `visual_engine/{svg,rig,motion}.py`, `render_engine/{frames,video,pipeline,captions,package,service}.py`, `apps/web` (`storyboard-view`, `render-studio`, `projects/[id]/page`, `lib/api.ts`, `types/{story,render}.ts`), `docs/{render-engine,story-engine}.md`, `tests/test_timeline.py`।
`apps/web/node_modules` ও `.next` zip-এ নেই।
