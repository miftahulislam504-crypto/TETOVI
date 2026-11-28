# Story-to-Video Automation System

## সম্পূর্ণ Technical & Implementation Plan

## 1. প্রকল্পের লক্ষ্য

একটি ওয়েবভিত্তিক সিস্টেম তৈরি করা হবে যেখানে ব্যবহারকারী বাংলা বা ইংরেজিতে
গল্প লিখবে। সিস্টেমটি গল্প বিশ্লেষণ করে Scene, Character, Emotion, Dialogue
ও Timeline তৈরি করবে; প্রতিটি Scene-এর জন্য 2D Visual তৈরি করবে;
Emotion-aware Text-to-Speech দিয়ে Voiceover বানাবে; এরপর Audio, Frame,
Subtitle, Music ও Sound Effect Synchronize করে GitHub Actions-এর মাধ্যমে
MP4 ভিডিও Render করবে।

**মূল নীতি:** কোনো Paid AI API ব্যবহার করা হবে না। AI মডেল ও TTS নিজের
Local Machine/Server-এ চালানো হবে। GitHub Actions মূলত Render ও Export
করবে। সফটওয়্যার/মডেলের লাইসেন্স, commercial-use শর্ত এবং GitHub usage
limits ব্যবহারের আগে যাচাই করতে হবে।

## 2. নির্ধারিত প্রাথমিক Scope

-   ভাষা: বাংলা ও English
-   Visual: Cinematic 2D Story Frames; পরবর্তী ধাপে reusable
    character-based 2D animation
-   Voice: একাধিক Open-source TTS model থেকে উপযুক্ত বাংলা/English voice
-   Emotion: narration segment অনুযায়ী emotion, speed, pitch, pause ও
    intensity control
-   Output: 16:9, 9:16, 1:1; প্রাথমিক Export 1080p MP4
-   Execution: Hybrid --- Local AI generation + GitHub Actions rendering
-   Input: Story text
-   Output: MP4, narration audio, subtitles, storyboard ও project data

## 3. System Architecture

``` text
Next.js Web App
      |
      v
FastAPI Backend
      |
      +---- Project / Job Manager
      |
      +---- Story Intelligence (Local LLM via Ollama)
      |          |
      |          +---- Story JSON
      |          +---- Scene & Dialogue
      |          +---- Character Bible
      |          +---- Emotion & Timing
      |
      +---- Voice Engine (Local TTS)
      |          |
      |          +---- Voice segments
      |          +---- Emotion/prosody processing
      |          +---- WAV audio
      |
      +---- Visual Engine
      |          |
      |          +---- Scene assets / SVG / illustrations
      |          +---- Storyboard frames
      |          +---- Camera & transition instructions
      |
      +---- Subtitle & Timeline Builder
                 |
                 v
          Render Package (JSON + assets + audio)
                 |
                 v
          GitHub Actions Workflow
                 |
                 +---- Remotion
                 +---- FFmpeg
                 |
                 v
             Final MP4
                 |
                 v
          Storage / Download
```

### Execution boundary

-   Local AI Server: LLM inference, TTS inference এবং প্রয়োজনে
    image/asset generation।
-   Backend: job orchestration, validation, timeline তৈরি ও render
    package প্রস্তুত।
-   GitHub Actions: render package নিয়ে Remotion/FFmpeg চালিয়ে MP4 তৈরি।
-   Web App: project তৈরি, editing, preview, job status ও download।
-   বড় model GitHub runner-এ চালানো হবে না; এতে runtime, RAM ও quota
    সমস্যা হতে পারে।

## 4. Technology Stack

  ---------------------------------------------------------------------------
  Layer                   Technology              দায়িত্ব
  ----------------------- ----------------------- ---------------------------
  Frontend                Next.js + TypeScript    Dashboard, Story Editor,
                                                  Storyboard, Preview

  UI                      Tailwind CSS +          Responsive interface
                          shadcn/ui               

  Backend                 Python + FastAPI        API, orchestration,
                                                  validation

  Local LLM runtime       Ollama                  Local story analysis

  LLM                     Qwen family বা সমমানের  Story-to-structured-scene
                          permissively licensed   conversion
                          model                   

  Schema validation       Pydantic                JSON schema validation

  TTS                     Piper / MMS-TTS বা      Voice generation
                          যাচাইকৃত Bengali-capable 
                          open model              

  Audio processing        FFmpeg + librosa        Audio cleanup, timing,
                                                  silence ও segment
                                                  processing

  Visual assets           SVG + PNG/WebP          Character, background,
                                                  props

  2D animation            Remotion + React        Scene composition, motion,
                                                  transitions

  Video processing        FFmpeg                  Audio mix, encode, final
                                                  MP4

  Automation              GitHub Actions          Automated rendering

  Database                SQLite (MVP), পরে       Projects, jobs, metadata
                          PostgreSQL/Supabase     

  File storage            Local filesystem (MVP), Audio, images, renders
                          পরে S3-compatible       
                          storage                 

  Testing                 Pytest + Playwright     Backend ও frontend tests
  ---------------------------------------------------------------------------

**Model selection rule:** কোনো মডেলকে শুধু নাম দেখে নির্বাচন করা হবে না।
বাংলা উচ্চারণ, naturalness, inference speed, hardware requirement, model
license এবং commercial-use permission পরীক্ষা করে নির্বাচিত হবে। TTS
model-এর বাংলা support নিশ্চিত না হলে সেটিকে Bengali production voice
হিসেবে ধরা যাবে না।

## 5. End-to-End Workflow

### Step 1 --- Story Input

ব্যবহারকারী: 1. নতুন Project তৈরি করবে। 2. গল্প paste বা লিখবে। 3. ভাষা,
ভিডিও aspect ratio, target duration এবং voice নির্বাচন করবে। 4. Generate
Storyboard চাপবে।

Backend একটি `project_id` ও processing job তৈরি করবে।

### Step 2 --- Story Intelligence

Ollama-তে চালানো LLM গল্পকে বিশ্লেষণ করে নিচের তথ্য তৈরি করবে:

-   Story summary
-   Character list ও Character Bible
-   Scene breakdown
-   Scene location, time ও mood
-   Narration ও dialogue
-   Emotion label
-   Visual description
-   Camera instruction
-   আনুমানিক scene duration
-   Transition instruction

LLM সরাসরি free-form output দেবে না; Pydantic schema অনুযায়ী JSON তৈরি ও
validate করা হবে। Invalid JSON হলে সীমিত retry হবে। ব্যবহারকারী
Storyboard অনুমোদন বা edit করতে পারবে।

### Step 3 --- Character Consistency

প্রতিটি Character-এর জন্য স্থায়ী profile তৈরি হবে:

-   Character ID ও নাম
-   বয়স-ধরনের বর্ণনা (গল্পে যতটুকু প্রয়োজন)
-   চুল, পোশাক, রং ও দৃশ্যমান বৈশিষ্ট্য
-   Front/side pose এবং facial expression assets
-   ব্যবহৃত asset reference

একই Character-এর জন্য সব Scene-এ একই asset/profile ব্যবহার করা হবে। প্রথম
সংস্করণে AI image generation বাধ্যতামূলক নয়; SVG/PNG asset library ও
template-based composition ব্যবহার করা হবে। পরে স্থানীয়ভাবে চালানো image
model যুক্ত করা যেতে পারে, যদি hardware ও license উপযুক্ত হয়।

### Step 4 --- Emotion-aware Voiceover

প্রতিটি narration/dialogue segment-এর সঙ্গে থাকবে:

-   Text
-   Speaker/voice ID
-   Emotion
-   Speed
-   Pitch
-   Pause before/after
-   Emphasis
-   Estimated duration

Voice pipeline: 1. Text normalization ও punctuation correction। 2. Voice
model অনুযায়ী text chunking। 3. Local TTS inference। 4. প্রয়োজন হলে speed,
pitch, gain ও pause processing। 5. WAV segment তৈরি। 6. Segment duration
মাপা। 7. Scene timeline-এ audio timing বসানো।

**Emotion implementation:** TTS model-এ native emotion control থাকলে
সেটি ব্যবহার করা হবে। না থাকলে prosody processing, punctuation, pause,
speed, pitch ও intensity দিয়ে সীমিত emotion simulation করা হবে। এটি
মানুষের অভিনয়ের সমতুল্য হবে---এমন নিশ্চয়তা দেওয়া যাবে না। Voice quality
review-এর জন্য প্রতিটি segment preview ও regenerate করা যাবে।

### Step 5 --- 2D Visual & Storyboard Generation

প্রতিটি Scene থেকে তৈরি হবে:

-   Background
-   Character placement
-   Character pose/expression
-   Props
-   Lighting ও color mood
-   Camera framing
-   Motion instruction
-   Start/end frame বা animation keyframes

প্রাথমিক MVP: - SVG/PNG layered assets - Template-based 2D composition -
Pan, zoom, parallax, fade ও simple movement - Scene transition

পরবর্তী সংস্করণ: - Character rigging - Lip-sync - Walk/gesture animation -
Reusable animation presets

প্রতিটি Scene-এর frame ব্যবহারকারী preview, replace বা edit করতে পারবে।

### Step 6 --- Timeline & Synchronization

একটি central timeline-এ সব media রাখা হবে:

-   Scene start/end time
-   Voice segment start/end
-   Visual duration
-   Subtitle start/end
-   Background music
-   Sound effects
-   Transition duration

Voiceover হবে timing-এর প্রধান reference। Scene duration voice segment-এর
দৈর্ঘ্য ও story pacing অনুযায়ী নির্ধারিত হবে। প্রয়োজন হলে visual hold, camera
motion বা transition দিয়ে duration পূরণ করা হবে। Music ও sound effect
narration ঢেকে ফেলতে পারবে না।

Subtitle voice segment থেকে তৈরি হবে; বাংলা font embedding ও Unicode
rendering পরীক্ষা করতে হবে।

### Step 7 --- Render Package

Backend একটি self-contained render package তৈরি করবে:

``` text
render-package/
├── project.json
├── timeline.json
├── scenes/
│   ├── scene-001.json
│   └── scene-002.json
├── assets/
│   ├── characters/
│   ├── backgrounds/
│   └── props/
├── audio/
│   ├── narration/
│   ├── music/
│   └── sfx/
├── subtitles/
│   └── captions.srt
└── fonts/
```

সব file reference, duration, resolution, frame rate ও codec metadata
validate করা হবে। Render package GitHub Actions-এ পাঠানোর উপযোগী হবে। বড়
asset repository-তে commit না করে artifact/object storage ব্যবহারের
ব্যবস্থা রাখতে হবে।

### Step 8 --- GitHub Actions Rendering

Workflow-এর কাজ:

1.  Render package download/checkout।
2.  Node.js ও Python dependencies install।
3.  Remotion composition build।
4.  Remotion দিয়ে scene animation render।
5.  FFmpeg দিয়ে narration, music, SFX ও subtitle mix।
6.  H.264 video ও AAC audio-সহ MP4 encode।
7.  Output file validate।
8.  MP4-কে GitHub Actions Artifact বা configured storage-এ upload।
9.  Backend-এ job status ও output reference update।

প্রস্তাবিত workflow file:

``` text
.github/workflows/render-video.yml
```

Workflow-এ থাকবে: - `workflow_dispatch` বা `repository_dispatch`
trigger - Input: project ID / render package reference - Dependency
caching - Render timeout ও retry policy - Artifact upload - Failure
log - Secrets শুধু প্রয়োজন হলে; কোনো AI API key নয়

GitHub Actions-এর free minutes, artifact retention, file size ও runner
limits প্রযোজ্য। বড়/দীর্ঘ ভিডিওর জন্য নিজস্ব runner বা local rendering
fallback রাখতে হবে।

### Step 9 --- Final Output

ব্যবহারকারী পাবে:

-   Final MP4
-   Voiceover WAV/MP3
-   Subtitle SRT
-   Storyboard preview
-   Project JSON
-   Render log ও status

## 6. Main Application Modules

1.  **Dashboard** --- Projects, recent renders, job status।
2.  **Story Editor** --- গল্প লেখা, paste, edit ও language নির্বাচন।
3.  **Story Analysis** --- Summary, characters, scenes ও emotion review।
4.  **Character Studio** --- Character profile ও asset management।
5.  **Voice Studio** --- Voice নির্বাচন, emotion, preview ও regenerate।
6.  **Storyboard Editor** --- Scene frame preview, replace ও reorder।
7.  **Timeline Editor** --- Voice, scene, subtitle, music ও SFX timing।
8.  **Video Preview** --- Render-এর আগে preview।
9.  **Render Queue** --- GitHub job status, logs ও retry।
10. **Export Library** --- MP4 ও project files download।

## 7. Database Design

প্রাথমিক Entity:

-   `users` --- ব্যবহারকারী
-   `projects` --- project settings ও story
-   `characters` --- character profiles
-   `scenes` --- scene data ও order
-   `voice_profiles` --- selected TTS voice metadata
-   `audio_segments` --- narration/dialogue ও generated audio references
-   `assets` --- image, background, prop ও font references
-   `timeline_tracks` --- audio/visual/subtitle timing
-   `render_jobs` --- GitHub run ID, status, error ও output reference

MVP-তে single-user local deployment হলে SQLite যথেষ্ট। Multi-user web
deployment করার সময় PostgreSQL/Supabase ব্যবহার করা হবে। Generated media
database-এ binary হিসেবে রাখা হবে না; file storage-এ রেখে reference
সংরক্ষণ করা হবে।

## 8. API Design

প্রাথমিক FastAPI endpoints:

``` text
POST   /api/projects
GET    /api/projects
GET    /api/projects/{project_id}
PUT    /api/projects/{project_id}

POST   /api/projects/{id}/analyze-story
GET    /api/projects/{id}/storyboard
PUT    /api/projects/{id}/scenes/{scene_id}

POST   /api/projects/{id}/generate-voice
POST   /api/projects/{id}/generate-visuals
POST   /api/projects/{id}/build-timeline

POST   /api/projects/{id}/render
GET    /api/render-jobs/{job_id}
POST   /api/render-jobs/{job_id}/retry

GET    /api/projects/{id}/exports
```

GitHub webhook/callback endpoint দিয়ে render completion ও failure status
update করা হবে। Callback authentication এবং job ID verification
বাধ্যতামূলক।

## 9. Folder Structure

``` text
story-to-video/
├── apps/
│   ├── web/                       # Next.js frontend
│   └── api/                       # FastAPI backend
├── packages/
│   ├── shared-types/              # Shared JSON types
│   └── render-contract/           # Render package schema
├── services/
│   ├── story-engine/
│   │   ├── analyzer.py
│   │   ├── scene_builder.py
│   │   └── character_builder.py
│   ├── voice-engine/
│   │   ├── tts_adapter.py
│   │   ├── emotion_processor.py
│   │   └── audio_mixer.py
│   ├── visual-engine/
│   │   ├── asset_manager.py
│   │   ├── scene_builder.py
│   │   └── animation_planner.py
│   └── timeline-engine/
│       ├── timeline_builder.py
│       └── subtitle_builder.py
├── render/
│   ├── remotion/
│   │   ├── src/
│   │   └── package.json
│   └── ffmpeg/
├── models/                        # Model configs; large weights external
├── assets/
│   ├── characters/
│   ├── backgrounds/
│   ├── props/
│   ├── music/
│   └── fonts/
├── storage/
│   ├── projects/
│   ├── audio/
│   ├── frames/
│   └── exports/
├── workers/
├── .github/
│   └── workflows/
│       └── render-video.yml
├── tests/
├── docker/
├── docs/
├── .env.example
└── README.md
```

## 10. Development Roadmap

### Phase 1 --- Foundation

-   Monorepo ও folder structure তৈরি।
-   Next.js frontend ও FastAPI backend setup।
-   SQLite database ও project CRUD।
-   Ollama local model integration।
-   Story JSON schema ও validation।

**Deliverable:** Story input থেকে validated scene JSON।

### Phase 2 --- Story Intelligence

-   Story analysis prompt ও structured output।
-   Character Bible generation।
-   Scene breakdown ও emotion tagging।
-   Storyboard review/edit interface।

**Deliverable:** সম্পাদনাযোগ্য Storyboard।

### Phase 3 --- Voice Engine

-   বাংলা/English TTS model benchmark।
-   Voice adapter interface।
-   Emotion/prosody controls।
-   Audio chunking, merge ও preview।
-   Subtitle text ও timing generation।

**Deliverable:** Scene অনুযায়ী narration audio।

### Phase 4 --- 2D Visual Engine

-   Character ও background asset library।
-   Scene composition templates।
-   SVG/PNG renderer।
-   Pan, zoom, transition ও simple animation।
-   Storyboard preview ও asset replacement।

**Deliverable:** Scene অনুযায়ী consistent 2D frames।

### Phase 5 --- Timeline & Video Rendering

-   Audio-driven timeline।
-   Subtitle, music ও SFX synchronization।
-   Remotion composition।
-   FFmpeg encoding।
-   Local render test।

**Deliverable:** Local machine-এ playable MP4।

### Phase 6 --- GitHub Automation

-   Render package upload।
-   GitHub Actions workflow।
-   Automated render ও artifact upload।
-   Job status callback।
-   Failure handling ও retry।

**Deliverable:** Button চাপলে automated MP4 export।

### Phase 7 --- Quality & Expansion

-   9:16 ও 1:1 formats।
-   Character rigging ও lip-sync।
-   Advanced emotion model integration।
-   Multi-voice dialogue।
-   Batch rendering ও project templates।

## 11. Quality Assurance

প্রতিটি render-এর আগে/পরে পরীক্ষা:

-   JSON schema valid কি না।
-   সব Scene-এর asset পাওয়া যাচ্ছে কি না।
-   Voice segment missing বা corrupt কি না।
-   Audio duration ও timeline match করছে কি না।
-   Subtitle timing ও বাংলা font ঠিক আছে কি না।
-   Character appearance consistent কি না।
-   Video resolution, frame rate ও codec সঠিক কি না।
-   MP4 file playable কি না।
-   Render failure হলে log ও retry কাজ করছে কি না।

প্রতিটি engine adapter-based হবে, যাতে একটি TTS বা LLM model বদলালে বাকি
system পরিবর্তন করতে না হয়।

## 12. গুরুত্বপূর্ণ Implementation Rules

1.  Paid AI API ব্যবহার করা যাবে না।
2.  সব AI inference Local Open-source model দিয়ে করতে হবে।
3.  প্রতিটি model ও asset-এর license যাচাই করতে হবে।
4.  বাংলা TTS benchmark না করে production voice নির্বাচন করা যাবে না।
5.  LLM output সবসময় schema validation-এর মধ্য দিয়ে যাবে।
6.  Story, scene, character, audio ও timeline আলাদা data structure-এ
    থাকবে।
7.  Voiceover হবে scene timing-এর primary reference।
8.  একই character-এর asset সব scene-এ reuse করতে হবে।
9.  AI generation ও video rendering আলাদা service হবে।
10. GitHub Actions-এ বড় AI model inference চালানো হবে না।
11. প্রতিটি generation job-এর status, logs ও error সংরক্ষণ করতে হবে।
12. প্রথমে working MVP; পরে advanced animation ও lip-sync।

## 13. MVP Completion Criteria

প্রথম কার্যকর সংস্করণ সম্পূর্ণ হবে যখন:

1.  ব্যবহারকারী বাংলা/English গল্প দিতে পারবে।
2.  AI গল্পকে Scene ও Character-এ ভাগ করতে পারবে।
3.  ব্যবহারকারী Scene ও Emotion edit করতে পারবে।
4.  Local TTS দিয়ে narration তৈরি হবে।
5.  প্রতিটি Scene-এর 2D frame তৈরি হবে।
6.  Audio ও frame timeline-এ synchronize হবে।
7.  Subtitle, background music ও sound effect যুক্ত হবে।
8.  GitHub Actions render job চালাতে পারবে।
9.  Final 1080p MP4 তৈরি ও download করা যাবে।
10. Render failure হলে কারণ দেখা ও পুনরায় render করা যাবে।

**চূড়ান্ত লক্ষ্য:** একটি Story Input → AI Story Analysis → Emotion Voiceover
→ 2D Storyboard/Animation → Audio-Visual Sync → GitHub Actions Render →
MP4 Download --- সম্পূর্ণ automated, modular এবং Paid AI API-মুক্ত production
system।
