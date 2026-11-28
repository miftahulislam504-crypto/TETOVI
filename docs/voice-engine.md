# Voice Engine (Phase 3)

Approved Storyboard থেকে Scene অনুযায়ী narration audio ও subtitle তৈরি করে।
Code: `apps/api/app/voice_engine/` (pipeline), `apps/api/app/tts/` (TTS adapter), UI: project page-এর "Voice" অংশ।

## Pipeline

```text
Storyboard (approved)
  -> planner      segment তালিকা: scene-এর narration আগে, তারপর dialogue; প্রতিটির emotion
  -> text         normalization ও sentence-wise chunking
  -> TTS adapter  প্রতি chunk-এর জন্য WAV (Piper / MMS / placeholder)
  -> FFmpeg       24 kHz mono, দুই প্রান্তের silence ছাঁটা, speed/pitch/gain, limiter
  -> segment WAV  chunk-গুলো sentence gap দিয়ে জোড়া; প্রতি chunk-এর মাপা সময় সংরক্ষিত
  -> scene mix    segment-গুলো pause_before/pause_after সহ একটি scene track-এ
  -> subtitles    chunk timing থেকে cue, SRT
```

Segment ID: `scene-001-s01` (scene-এর ভেতরে ক্রম)। একই scene-এর dialogue একই voice-এ বলা হয়;
character-ভিত্তিক আলাদা voice Phase 7-এ (multi-voice dialogue)।

## প্রয়োজনীয় জিনিস

- **FFmpeg** (`ffmpeg` command PATH-এ, অথবা `FFMPEG_PATH`)। এটি ছাড়া কোনো audio তৈরি হয় না।
- একটি TTS voice। কিছু না থাকলে built-in `placeholder` voice দিয়ে pipeline চালানো যায়; সেটি **কথা বলে না**,
  শুধু প্রতি শব্দে একটি tone বাজায়। কোনো আসল ভিডিওতে ব্যবহার করবেন না।

### Voice সেটআপ

1. `models/voices.example.json` কপি করে `models/voices.json` নামে রাখুন এবং দরকারি voice রাখুন।
2. Piper voice: `.onnx` ও `.onnx.json` ফাইল `models/piper/`-এ রাখুন (Piper-এর voices repository:
   `rhasspy/piper-voices`, Hugging Face)। Piper প্রোগ্রাম PATH-এ না থাকলে `PIPER_BINARY` দিন
   (যেমন `python -m piper`)। `model`/`config`-এর relative path `voices.json`-এর folder থেকে ধরা হয়।
3. MMS voice: `pip install torch transformers`। Model প্রথমবার ব্যবহারে একবার নামে। ডাউনলোড বন্ধ রাখতে
   `MMS_LOCAL_FILES_ONLY=1`।
4. API আবার চালু করুন (`voices.json` শুরুতে একবার পড়া হয়)।

`voices.json`-এর প্রতিটি voice: `id`, `label`, `engine` (`piper` | `mms`), `language` (`bn` | `en`),
`model`, ঐচ্ছিক `config`, `speaker` (multi-speaker Piper model-এর জন্য), `verified`, `license`।

## License সতর্কতা (plan, rule 3)

- **Meta MMS-TTS** (`facebook/mms-tts-ben`, `facebook/mms-tts-eng`): Hugging Face model card অনুযায়ী
  **CC-BY-NC 4.0**, অর্থাৎ non-commercial। Commercial ভিডিওতে ব্যবহার করা যাবে না।
- **Piper Bengali voice** (`bn_BD-google-medium`): একটি third-party mirror-এর তালিকা অনুযায়ী license
  CC BY-SA 4.0 (share-alike, attribution লাগে)। এটি আমি মূল MODEL_CARD-এ মিলিয়ে দেখিনি। ব্যবহারের আগে
  voice-এর নিজের `MODEL_CARD` পড়ুন।
- Piper প্রোগ্রামের নিজের license সংস্করণ ভেদে আলাদা হতে পারে। যাচাই করুন।

`voices.json`-এর `license` ক্ষেত্রে যাচাই করা শর্ত লিখে রাখুন; UI সেটি দেখায়।

## Benchmark (বাংলা TTS production-এ নেওয়ার আগে বাধ্যতামূলক)

```bash
cd apps/api
python -m tools.benchmark_tts --voice piper-bn-google
```

প্রতিটি test বাক্যের WAV এবং `report.md` তৈরি হয় (`storage/benchmarks/<voice>/`)। গতি (real-time factor)
মাপা হয়; **উচ্চারণ ও naturalness কোনো প্রোগ্রাম মাপতে পারে না**, তাই একজন বাংলাভাষী প্রতিটি ফাইল শুনে
1 থেকে 5 নম্বর দেবেন। বাক্যগুলো বিশেষভাবে বেছে নেওয়া: যুক্তাক্ষর, প্রশ্ন, বিস্ময়, কথায় লেখা সংখ্যা, লম্বা বাক্য।

প্রস্তাবিত গ্রহণ-মানদণ্ড (আপনি বদলাতে পারেন): কোনো বাক্যের উচ্চারণ 3-এর নিচে নয়, গড় naturalness
কমপক্ষে 3, এবং real-time factor ব্যবহার-যোগ্য। গ্রহণ করলে `voices.json`-এ `"verified": true` দিন। UI-তে
`verified` না হওয়া voice-এর পাশে "not benchmarked" দেখায়।

Multi-speaker Piper model (যেমন Bengali voice-এ একাধিক speaker) হলে প্রতিটি `speaker` index আলাদা `id` দিয়ে
`voices.json`-এ রেখে benchmark করুন।

## Emotion

কোনো পরিকল্পিত engine (Piper, MMS) নিজে emotion নিয়ন্ত্রণ করে না। তাই emotion হলো speed, pitch, loudness
ও pause দিয়ে সীমিত অনুকরণ; অভিনয়ের সমতুল্য নয়। সংখ্যাগুলো প্রাথমিক মান, কান দিয়ে ঠিক করার জন্য
(`app/voice_engine/emotion.py`)।

| Emotion | Speed | Pitch (semitone) | Gain (dB) | Pause before | Pause after |
| --- | --- | --- | --- | --- | --- |
| neutral | 1.00 | 0 | 0 | 0.10 | 0.30 |
| happy | 1.08 | +1.0 | +0.5 | 0.05 | 0.25 |
| sad | 0.88 | -1.5 | -1.5 | 0.20 | 0.50 |
| angry | 1.10 | +0.5 | +2.0 | 0.05 | 0.25 |
| fearful | 1.12 | +1.5 | -0.5 | 0.10 | 0.30 |
| surprised | 1.05 | +2.0 | +1.0 | 0.10 | 0.35 |
| tense | 0.95 | 0 | -0.5 | 0.15 | 0.40 |
| calm | 0.92 | -0.5 | -1.0 | 0.15 | 0.45 |
| hopeful | 1.00 | +0.8 | 0 | 0.10 | 0.35 |
| determined | 0.97 | -0.5 | +1.0 | 0.10 | 0.30 |

Narration-এর emotion = scene-এর emotion; dialogue-এর emotion = ওই line-এর emotion। প্রতি segment-এ
**intensity** (0 = neutral, 1 = preset, 2 = দ্বিগুণ) এবং speed, pitch, pause আলাদাভাবে বদলানো যায়।
Pitch সরানো হয় sample rate বদলে ও tempo ফিরিয়ে; প্রায় 2 semitone পর্যন্ত চলে, তার বেশি হলে কৃত্রিম শোনায়।

## একাধিক voice (Phase 7)

প্রতিটি character-এর সংলাপ আলাদা voice-এ বলানো যায়। Narration সবসময় project-এর voice-এ (UI-তে "Narrator voice")।
কোনো character-এর নিজের voice না থাকলে তার সংলাপও project-এর voice-এ হয়।

- Voice পছন্দ থাকে `character_voices` table-এ (project, character, voice)। Project মুছলে তা-ও মোছে।
- নিয়ম একটাই: voice-এর ভাষা project-এর ভাষার সমান হতে হবে। Storyboard-এ নেই এমন character বা অচেনা voice 422।
- কোনো character-এর voice বদলালে **শুধু তার** segment outdated হয় (audio hash-এ voice আছে); বাকিগুলো যেমন ছিল।
- Generate করার সময় যে voice-গুলো সত্যি লাগবে শুধু সেগুলো যাচাই হয়। একটি voice মুছে গেলে (যেমন Piper model সরানো হলো) যে scene সেটি লাগে না তা তখনও তৈরি হয়; যেটি লাগে সেখানে character-এর নাম সহ ব্যাখ্যা আসে।
- এক Piper model-এ একাধিক speaker থাকলে `models/voices.json`-এ একই `model` ও ভিন্ন `speaker` দিয়ে কয়েকটি voice লিখুন।
- Placeholder voice-এ সব voice একই শোনায়: পার্থক্য শোনার জন্য আসল Piper/MMS voice লাগবে।

## Emotion model ও ElevenLabs voice (Phase 8)

### Emotion model: `basic` ও `contextual`

Project-প্রতি একটি পছন্দ (Voice Studio-র "Emotion" অংশ; `PUT /api/projects/{id}/voice/emotion-model`)। ডিফল্ট `basic`: প্রতিটি line শুধু নিজের emotion label থেকে পড়া হয় (Phase 3-এর মতোই, একটুও বদলায়নি)। `contextual`-এ একই preset-এর ওপর আশপাশ দেখে সামান্য বদল হয় (`voice_engine/emotion_model.py`):

| নিয়ম | প্রভাব |
| --- | --- |
| প্রতিটি `!` (বড়জোর দুটি) | intensity +0.15 করে |
| শেষে `...` বা `…` | intensity -0.15 ও line-এর পরে +0.25 s বিরতি (স্বর মিলিয়ে যায়) |
| আগের line-এর emotion থেকে বদল, একই scene-এ | line-এর আগে +0.15 s নীরবতা |
| ঐ বদল নতুন scene-এ | +0.20 s (ছবিও তখন বদলায়) |
| গল্পের শেষ line | line-এর পরে +0.5 s |

- আপনি হাতে যা দিয়েছেন (intensity, speed, pitch, বিরতি) তা সবসময় জেতে।
- এটা **বিধির তালিকা, শেখানো model নয়**: গল্প বোঝে না, শুধু যতিচিহ্ন ও emotion label-এর ক্রম দেখে। সংখ্যাগুলো ঠিক করার জন্য প্রথম থেকেই কান লাগবে (preset-এর মতোই); ধ্রুবক ফাইলের মাথায়।
- Model বদলালে শুধু সেই line outdated হয় যার **শব্দ** বদলায় (speed/pitch/gain/`sentence_gap`)। শুধু বিরতি বদলালে audio আবার তৈরি হয় না, scene track আবার mix হয় (হাতে বিরতি দেওয়ার মতোই)।

### যে voice নিজেই emotion অভিনয় করে

`native_emotion` voice (এখন শুধু `elevenlabs`) emotion ও intensity-র নির্দেশ পায়। তার ওপর আবার speed/pitch/loudness বাঁকানো হয় না (দুবার অভিনয় হত); বিরতি আগের মতোই emotion থেকে আসে, আর হাতে দেওয়া speed/pitch থাকলে তা প্রযোজ্য। Audio hash-এ এই নির্দেশ ঢোকে, তাই emotion বদলালে audio outdated হয়; অন্য voice-এর hash একটুও বদলায়নি।

### ElevenLabs voice সেটআপ

1. `.env`-এ `ELEVENLABS_API_KEY=...` (key কখনো commit করবেন না; `.env` git-এ যায় না)।
2. `models/voices.json`-এ voice যোগ করুন (`models/voices.example.json`-এ দুটি নমুনা আছে): `"engine": "elevenlabs"`, `"provider_voice_id"` (ElevenLabs-এর voice-এর id), `"model"` (না দিলে `eleven_v3`)।
3. Voice Studio-তে voice বেছে নিন। Narrator বা শুধু কয়েকজন character-এর voice হিসেবে।

**বাংলার জন্য `eleven_v3`।** ElevenLabs-এর নথিতে Eleven v3-এর ভাষা-তালিকায় Bengali আছে; Multilingual v2-এর তালিকায় আমি Bengali দেখিনি। নথিতে নতুন model (Eleven v4) সুপারিশের উল্লেখও আছে; তার model id ও settings আমি যাচাই করিনি। `model` ঘরে বদলানো যায়, তবে `eleven_v3` ছাড়া অন্য model-এ আমার code `voice_settings` (stability, similarity, style) পাঠায়, tag নয়: নতুন model-এ তা কাজ না-ও করতে পারে।

### Credit: ১ credit = ১ অক্ষর, শব্দ নয়

ElevenLabs-এর pricing পাতা অনুযায়ী text-to-speech-এ **পাঠানো text-এর প্রতি অক্ষরে ১ credit** (Flash/Turbo model-এ অর্ধেক)। তাই মাসে 10,000 credit মানে প্রায় **10,000 অক্ষর**, আনুমানিক **১০ মিনিটের** কথা (Flash/Turbo-তে ২০): 10,000 শব্দ নয়। বাংলায় এক শব্দে গড়ে পাঁচ-ছয় অক্ষর, তাই মাসে হাজার-দুয়েক শব্দের মতো, শব্দের দৈর্ঘ্যে ওপর-নিচ হয়।

- `eleven_v3`-এ emotion একটি **audio tag** (যেমন `[sad] `) হয়ে text-এ যোগ হয়, আর tag-ও অক্ষর হিসেবে গোনা হয়: `[sad] ` ছয় credit। তাই neutral line ও খুব হালকা emotion (intensity 0.4-এর নিচে) tag পায় না। Tag-এর তালিকা `tts/elevenlabs.py`-এর `V3_TAGS`; এর মধ্যে `sad`, `angry`, `happily` ElevenLabs-এর নথিতে আছে, বাকিগুলো আমার অনুমান, কানে যাচাই করা হয়নি।
- প্রতিটি sentence আলাদা request, তাই tag প্রতি sentence-এ একবার করে গোনা হয়।
- **খরচ কমানোর উপায়:** Narration Piper/MMS-এ (বিনা খরচে, নিজের মেশিনে) রেখে শুধু মূল character-এর সংলাপ ElevenLabs-এ দিন (Character voices)।

**Ledger (`tts/usage.py`, table `tts_usage`)।** প্রতিটি request পাঠানোর আগে খরচ ধরা হয়, ব্যর্থ হলে ফেরত। সীমা (`ELEVENLABS_MONTHLY_CREDITS`, ডিফল্ট 10000) পেরোলে request আর যায় না: ঐ line ব্যর্থ হয় (বার্তা সহ), অন্য voice-এর line তৈরি হতে থাকে। Service-এর উত্তরে `character-cost` header থাকলে সেই সংখ্যা আমার হিসাবের জায়গায় বসে। Service নিজে "credit শেষ" বললে ledger পূর্ণ ধরা হয়। সীমাবদ্ধতা:

- এটি **এই মেশিনের নিজস্ব গণনা**। একই key দিয়ে ওয়েবসাইটে বা অন্য প্রোগ্রামে খরচ হলে তা দেখতে পায় না। ড্যাশবোর্ডের সংখ্যা মিলিয়ে নিতে Voice Studio-র "Correct the count" (বা `PUT /api/voice/credits`)।
- Credit-এর period পঞ্জিকা-মাস ধরা হয়; আপনার plan অন্য দিনে reset হলে `ELEVENLABS_RESET_DAY` দিন।
- তাই **পাঠানোর আগের হিসাব** (`GET /api/projects/{id}/voice/credits`, Voice Studio-তে দেখা যায়) সর্বোচ্চ খরচ দেখায়; আগে তৈরি বা cache-এ থাকা line-এ খরচ নেই।

**Cache।** কেনা audio `storage/tts_cache/elevenlabs/`-এ থাকে (voice, model, পাঠানো text ও settings-এর hash দিয়ে)। "Regenerate all" বা project মুছে নতুন করে বানালেও একই line আবার কিনতে হয় না। Credit শেষ হলেও cache-এর line পাওয়া যায়।

**License।** Free plan-এ commercial license নেই (pricing পাতায় তা Starter থেকে শুরু); attribution লাগতে পারে। ভিডিও প্রকাশের আগে plan-এর শর্ত দেখুন (plan-এর rule 3)। Free plan-এ API দিয়ে Voice Library-র voice চলে না, এমন ধারণা আমার আছে কিন্তু নিশ্চিত নই: error এলে বার্তায় কারণ দেখাবে, তখন ElevenLabs-এর ডিফল্ট voice নিন।

**Plan-এর rule 1 ও 2-এর সঙ্গে সম্পর্ক।** Plan বলেছে সব AI inference local হবে। ElevenLabs একটি বাইরের (বিনামূল্যের সীমার) সেবা, আপনি এই ধাপে তা ব্যবহারের অনুমতি দিয়েছেন। এটি ঐচ্ছিক: key না দিলে কিছু বদলায় না, আর কোনো অংশ এর ওপর নির্ভর করে না।

**যাচাই:** adapter আসল ElevenLabs-এ চালানো হয়নি (এই পরিবেশে network নেই); test চলেছে localhost-এর একটি নকল server-এ, যা নথি অনুযায়ী লেখা (endpoint `POST /v1/text-to-speech/{voice_id}?output_format=pcm_24000`, header `xi-api-key`, body-তে `text`, `model_id`, `voice_settings`)। প্রথম আসল চালানোয় error এলে বার্তা পড়ুন: 401 মানে key, `quota_exceeded` মানে credit, 422 মানে field।

### নতুন endpoint

| Method | Path | কাজ |
| --- | --- | --- |
| PUT | `/api/projects/{id}/voice/emotion-model` | `{ "emotion_model": "basic" \| "contextual" }`; state ফেরত |
| GET | `/api/projects/{id}/voice/credits` | credit-এর অবস্থা ও pending line-এর সর্বোচ্চ খরচ |
| GET, PUT | `/api/voice/credits` | credit-এর অবস্থা; `{ "used": n }` দিয়ে গণনা শুধরানো |

`GET /api/voices` ও state-এ নতুন field: voice-এ `native_emotion`, state-এ `emotion_model`।

## Data ও file

- Audio: `storage/audio/<project_id>/segments/<segment_id>.wav` ও `.../scenes/<scene_id>.wav`
  (mono, 16-bit, 24 kHz)। Project মুছলে এই folder-ও মোছে।
- DB: `audio_segments` table। শুধু user-এর override, audio file-এর reference, audio hash, chunk timing ও
  scene-এর ভেতরের সময় থাকে। Text, emotion ও pause Storyboard থেকে প্রতিবার হিসাব হয়, তাই পুরোনো হয় না।
- **Outdated** (stale) segment: Storyboard-এর text/emotion, voice, বা speed/pitch/intensity বদলালে segment
  পুরোনো হয়। Pause বদলালে audio পুরোনো হয় না; scene track সঙ্গে সঙ্গে নতুন করে জোড়া হয়।
- Storyboard edit করলে approval বাতিল হয় (Phase 2 নিয়ম), তাই নতুন করে generate করতে আবার approve করতে হয়।

## API

| Method | Path | কাজ |
| --- | --- | --- |
| GET | `/api/voices` | সব voice, প্রতিটির availability, `ffmpeg_available` |
| GET | `/api/projects/{id}/voice` | সব segment-এর অবস্থা, scene ও মোট দৈর্ঘ্য |
| POST | `/api/projects/{id}/voice/generate` | `{scene_id?, force?}`: না থাকা, outdated বা failed segment তৈরি |
| POST | `/api/projects/{id}/voice/segments/{sid}/regenerate` | একটি segment আবার তৈরি |
| PUT | `/api/projects/{id}/voice/segments/{sid}` | speed, pitch, intensity, pause override (পুরো প্রতিস্থাপন) |
| PUT | `/api/projects/{id}/voice/cast` | `{voices: {character_id: voice_id \| null}}`: character-প্রতি voice (পুরো প্রতিস্থাপন); state ফেরত দেয়, তাতে `cast` তালিকা |
| GET | `/api/projects/{id}/voice/segments/{sid}/audio` | segment-এর WAV (Range সমর্থিত) |
| GET | `/api/projects/{id}/voice/scenes/{scene_id}/audio` | scene-এর narration track |
| GET | `/api/projects/{id}/subtitles.srt` | সব scene তৈরি থাকলে SRT |

Generation synchronous। UI scene ধরে একটি একটি করে অনুরোধ পাঠায়, তাই অগ্রগতি দেখা যায়। কোনো segment ব্যর্থ হলে
বাকিগুলো চলতে থাকে; ব্যর্থতা segment-এ ও `generation_jobs`-এ (kind `generate_voice`) থাকে। Voice চালানোই না
গেলে (Piper/FFmpeg নেই) 503, engine-এর ভুল হলে 502।

## সীমাবদ্ধতা

- **সংখ্যা** (যেমন `১২৫`, `125`) নিজে থেকে কথায় বদলায় না। বাংলা সংখ্যার উচ্চারণ নিয়মিত নয়; গল্পে কথায় লিখুন।
- Unicode রূপ (NFC/NFD) বদলানো হয় না, কারণ বাংলা অক্ষরের (ড়, ঢ়, য়) দুই রূপ আছে এবং প্রতিটি model তার প্রশিক্ষণের রূপ চায়।
  কোনো voice কোনো অক্ষর ভুল পড়লে benchmark-এ ধরা পড়বে।
- Word-level emphasis নেই: Piper ও MMS-এ SSML নেই।
- Subtitle timing sentence (chunk) পর্যায়ে মাপা; লম্বা chunk ভাগ করলে সময় অক্ষর-অনুপাতে ভাগ হয়, শব্দ-স্তরে নয়।
- SRT-তে scene-গুলো একটির পর একটি বসানো। Phase 5-এ transition বা gap এলে সময় সরাতে হবে।
- Loudness সব segment-এ সমান করা হয় না; চূড়ান্ত mix Phase 5-এ।
- MMS ও Piper adapter বাস্তব model দিয়ে চালানো হয়নি (এই পরিবেশে model নেই)। Command গঠন ও error-handling
  নকল program দিয়ে test করা হয়েছে।
