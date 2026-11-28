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
