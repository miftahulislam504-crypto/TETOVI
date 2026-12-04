# Story-to-Video — Update Plan v2 (Quality Reset)

**তারিখ:** ২৯ নভেম্বর ২০২৬ (v2.1: আপনার ৮টি সিদ্ধান্ত, অংশ 8.2; v2.2: reference ভিডিও মেপে অংশ 3 নতুন; v2.3: Style Preset, কথোপকথন-অগ্রাধিকার, Islamic/History pack, Subtitle ডিফল্ট বন্ধ, অংশ 5-এর Phase 16)
**ভিত্তি:** `story-to-video-complete-plan.md`, `story-to-video-phase8.zip` (কোড পড়ে দেখা), ৭টি screenshot, ৩টি reference ভিডিও (link ও আপলোড করা mp4)
**এই ফাইলের অবস্থান:** মূল প্ল্যানের পরের ধাপ। Phase 9 থেকে 15 এখান থেকে শুরু; `Progress.md`-এ Phase 8-এর নিচে এই phase-গুলো যোগ হবে।

---

## 0. এক নজরে

আলহামদুলিল্লাহ। গল্প থেকে MP4 পর্যন্ত পুরো পথ প্রথমবার আসল GitHub Actions-এ চলেছে এবং ভিডিও (1080x1920, 30 fps, ৪৬ সেকেন্ড, 3.3 MB) তৈরি হয়েছে। Phase 5-6-এর জন্য এটাই সবচেয়ে বড় প্রমাণ।

কিন্তু ভিডিওটি এখনও "সঠিক 2D animation" নয়। পাইপলাইন যান্ত্রিকভাবে চলছে, কিন্তু **কনটেন্টের মান** (গল্প ভাঙা, দৃশ্য বাছা, চরিত্র, ভয়েস, subtitle) প্রত্যাশার অনেক নিচে।

আমার আনুমানিক হিসাব (মাপা নয়, কোড ও screenshot দেখে): পাইপলাইনের কাঠামো প্রায় ৮৫-৯০% তৈরি; কিন্তু "ঠিক ছবি, ঠিক চরিত্র, ঠিক জায়গা"-র আউটপুট মান প্রায় ২৫-৩০%।

### মূল সমস্যা ৫টি

1. **গল্প ভাঙা:** একটি ছোট model (`qwen2.5:3b`) এক ধাপে পুরো গল্প ভাঙছে এবং বাংলা লেখাও নিজেই লিখছে। ফলে গল্প বদলে যাচ্ছে, শব্দ ভাঙছে, একই বাক্য বার বার আসছে, scene মাত্র ২টা।
2. **504:** বড় কাজ একটি HTTP request-এ synchronous চলে।
3. **ছবি মেলে না:** Visual library খুব ছোট (10 background, 10 prop, 3 pose) এবং গ্রামকেন্দ্রিক। না মিললে সতর্ক করে না, চুপচাপ ডিফল্ট বসায়।
4. **ভঙ্গুর পরিবেশ:** ffmpeg হারিয়ে যায় (audio generate বন্ধ), বাংলা ফন্ট repo-তে নেই (subtitle আঁকা হয় না)।
5. **মান যাচাইয়ের gate নেই:** ভাঙা storyboard-ও Approve করা যায়; 110টি test কখনো চলেনি; UI কখনো browser-এ যাচাই হয়নি।

### v2-এর মূল সিদ্ধান্ত

- **LLM হবে পরিচালক, লেখক নয়।** Narration ও dialogue ব্যবহারকারীর লেখা হুবহু থাকবে। LLM শুধু ইংরেজিতে ট্যাগ বসাবে (জায়গা, জিনিসপত্র, ভঙ্গি, emotion)।
- **কোড কাঠামো ঠিক করবে।** অনুচ্ছেদ ভাগ, বক্তা শনাক্ত, scene সংখ্যা, সময়: সব deterministic কোড। LLM-কে ছোট ছোট কাজ দেওয়া হবে।
- **বন্ধ শব্দভান্ডার + Scene Graph।** গল্প ও ছবির মাঝে একটিই চুক্তি। না মিললে "review দরকার" চিহ্ন, চুপচাপ ডিফল্ট নয়।
- **Asset kit বড় হবে** (30 জায়গা, 100 prop, 14 pose, metaphor দৃশ্য) এবং ঐচ্ছিকভাবে AI-generated background।
- **প্রতি ধাপে quality gate** এবং একটি "Golden Story" (`my life my rules`) দিয়ে নিয়মিত regression। (Golden Story মানে আপনার দেওয়া ওই গল্পটিই, শুধু পরীক্ষার স্থির নমুনা হিসেবে ব্যবহার; অংশ 6 দেখুন।)

**v2.1-এ যা যোগ হলো (আপনার সিদ্ধান্ত অনুযায়ী):**
- **Remotion:** ভালো হলে সেটাই করা হবে। আগে ছোট spike (9.8) দিয়ে প্রমাণ নেওয়া হবে, পাস করলে Phase 13-এ Remotion renderer; FFmpeg fallback থাকবে।
- **Groq** হবে প্রথম Free LLM provider (10.8); local Ollama fallback।
- **Voice হবে local-first:** ElevenLabs ঐচ্ছিক ও কম; আগে local বাংলা TTS bake-off (9.9, 12.2)।
- **Music/SFX শুধু CC0;** license-যাচাই সহ (12.6, 12.7)।
- দৈর্ঘ্য: স্বাভাবিক দৈর্ঘ্য; art style: flat vector।

**v2.3-এ যা যোগ হলো (reference ও আপনার অগ্রাধিকার অনুযায়ী):**
- **Style Preset:** কথোপকথন (সাজিদ-ধরন) **প্রথম**, ইতিহাস/ইসলামিক দ্বিতীয়, তারপর narrated cinematic ও দ্রুত pantomime। প্রতিটি preset-এর মান আপনি বদলাতে পারবেন (Phase 16)।
- **Subtitle ডিফল্ট বন্ধ;** চাইলে চালু। SRT ফাইল সবসময় ডাউনলোডযোগ্য।
- **Music ও SFX ঐচ্ছিক,** preset ভেদে ডিফল্ট আলাদা।
- **এক master থেকে 16:9 ও 9:16:** কথোপকথনের লম্বা ভিডিও ও Shorts দুটোই।
- **Script mode:** `নাম: সংলাপ` ও `[জায়গা: লাইব্রেরি]` hint দিয়ে "ঠিক জায়গা, ঠিক বক্তা" আপনার হাতে নিশ্চিত করা (10.2)।

---

## 1. মূল প্ল্যান বনাম বাস্তব

### 1.1 Phase অনুযায়ী অবস্থা

| মূল প্ল্যানের Phase | কোড/কাঠামো | আসল আউটপুটে | মন্তব্য |
| --- | --- | --- | --- |
| 1 Foundation | সম্পন্ন | আংশিক | `analyze-story` synchronous, তাই 504 |
| 2 Story Intelligence | সম্পন্ন | **ব্যর্থ** | Bible ও scene ভাঙা; ২টি scene |
| 3 Voice Engine | সম্পন্ন | আংশিক | কোনো বাংলা voice benchmark হয়নি; ffmpeg না পেলে generate বন্ধ |
| 4 2D Visual Engine | সম্পন্ন | **ব্যর্থ** | Library ছোট; জায়গা/জিনিস মেলে না |
| 5 Timeline ও Render | সম্পন্ন (FFmpeg, Remotion নয়) | আংশিক | বাংলা ফন্ট নেই, subtitle আঁকা হয়নি; music শোনা হয়নি |
| 6 GitHub Automation | সম্পন্ন | **সম্পন্ন** | আসল run সফল (২৯ নভেম্বর); সময়/minutes মাপা বাকি |
| 7 Quality ও Expansion | সম্পন্ন (basic) | যাচাই হয়নি | Rig, lip-sync, multi-voice আসল voice-এ দেখা হয়নি |
| 8 Emotion, Batch, Template | সম্পন্ন (code) | যাচাই হয়নি | ElevenLabs তালিকায় আছে; আসল generate দেখা যায়নি |

### 1.2 MVP Completion Criteria (মূল প্ল্যান, অংশ 13)

| # | মানদণ্ড | অবস্থা |
| --- | --- | --- |
| 1 | বাংলা/English গল্প দেওয়া | সম্পন্ন |
| 2 | AI গল্পকে Scene ও Character-এ ভাগ করে | **ব্যর্থ** (কাজ করে, কিন্তু ফল ভুল) |
| 3 | Scene ও Emotion edit করা যায় | আংশিক (scene যোগ/মোছা/ক্রম বদল নেই) |
| 4 | Local TTS দিয়ে narration | আংশিক (কোনো voice যাচাইকৃত নয়) |
| 5 | প্রতি scene-এর 2D frame | আংশিক (তৈরি হয়, কিন্তু প্রাসঙ্গিক নয়) |
| 6 | Audio ও frame synchronize | সম্পন্ন |
| 7 | Subtitle, music, sound effect | আংশিক (subtitle ছবিতে নেই; music/ambient সিন্থেটিক ও না-শোনা; SFX নেই) |
| 8 | GitHub Actions render | **সম্পন্ন** |
| 9 | Final 1080p MP4 | **সম্পন্ন** |
| 10 | ব্যর্থতার কারণ দেখা ও পুনরায় render | আংশিক (render log ভালো; 504-র মতো ত্রুটি অস্পষ্ট) |

### 1.3 মূল প্ল্যানের Module (অংশ 6)

| Module | অবস্থা |
| --- | --- |
| Dashboard, Story Editor, Story Analysis | আছে |
| Character Studio | আংশিক: শুধু Bible edit; character sheet/asset ব্যবস্থাপনা নেই |
| Voice Studio | আছে |
| Storyboard Editor | আংশিক: scene যোগ/মোছা/ক্রম বদল নেই (scene id ক্রমিক বলে Phase 4-এ বাদ গিয়েছিল) |
| Timeline Editor | নেই: শুধু দেখা যায়, হাতে বদলানো যায় না |
| Video Preview, Render Queue, Export Library | আছে |

### 1.4 মূল প্ল্যান থেকে সরে যাওয়া (জেনেশুনে)

- **Remotion বাদ, FFmpeg + SVG renderer।** Phase 5-এর সিদ্ধান্ত; আসল GitHub-এ কাজ করেছে। **v2.1:** আপনি বলেছেন Remotion ভালো হলে সেটাই করা ভালো, তাই 9.8-এর spike পাস করলে Phase 13-এ Remotion-এ যাওয়া হবে (FFmpeg পথ fallback ও Preview হিসেবে থাকবে)।
- **`services/*` folder-এর বদলে `apps/api/app/*`** (hyphen-folder import সমস্যা)।
- **Rule 2 ("সব AI inference local"):** `Progress.md` অনুযায়ী Free API ব্যবহারের অনুমতি আগেই দেওয়া আছে এবং ElevenLabs adapter ইতিমধ্যে যোগ হয়েছে। প্রস্তাব: "Paid নয়, Free-tier ঐচ্ছিক provider হিসেবে, local fallback সবসময় থাকবে।" **v2.1: আপনি নিশ্চিত করেছেন; প্রথম provider Groq (10.8)।**

---

## 2. Screenshot থেকে পাওয়া সমস্যা ও মূল কারণ

| # | যা দেখা গেছে | মূল কারণ (কোড দেখে) | সমাধান |
| --- | --- | --- | --- |
| 1 | Regenerate storyboard চাপলে "The request failed with status 504" | `analyze-story` synchronous (Phase 1 সিদ্ধান্ত)। Frontend সরাসরি API ডাকে (`NEXT_PUBLIC_API_URL`)। ছোট CPU-তে LLM দেরি করলে মাঝের proxy (Codespaces forward) 504 দেয়: এটি অনুমান, API log দেখে নিশ্চিত করা বাকি। ত্রুটির বার্তাও অস্পষ্ট | 9.1 |
| 2 | Title ও summary-তে "আমার নিwebtokenমম" | ছোট model বাংলা শব্দ ভেঙে ফেলছে। `prompts.py` তাকে বাংলায় title, summary, narration লিখতে বলে | 10.1, 10.3 |
| 3 | "তার মানুষগুলোর প্রতি ভাবে" বার বার; Character-এর Hair/Features-এ "কালো বুকের মানুষের..." বার বার | Repetition loop। `ollama.py`-তে `repeat_penalty`, `num_predict`, `stop` নেই। Validator (`scene_builder.py`, `character_builder.py`) শুধু কাঠামো দেখে, তাই ভাঙা output "valid" ধরা হয় | 10.6, 10.7 |
| 4 | মাত্র ২টি scene, অথচ গল্পে প্রায় ২৮টি অনুচ্ছেদ | Prompt-এ শুধু "A story usually needs several scenes"। ন্যূনতম scene সংখ্যার নিয়ম নেই; model গল্প সংক্ষেপ করে ফেলেছে | 10.5 |
| 5 | গল্পে নেই এমন দৃশ্য "বন্ধুর বাড়ি"; অথচ শুরু রাত ২টায় জানালার পাশে | LLM গল্প নতুন করে লিখেছে। "গল্পের সবটুকু narration-এ আছে কি" এমন কোনো check নেই | 10.2, 10.6 |
| 6 | Character শুধু "রাফি" (বন্ধু নেই); বয়স "তৃতীয় বয়স"; Visuals-এ শুধু "Adult, short hair, trousers" | ইংরেজিতে লেখার নির্দেশ উপেক্ষা করে বাংলায় ভাঙা লেখা। Bible থেকে চেহারায় যাওয়ার ধাপ অচেনা শব্দে ডিফল্টে যায়। নামহীন চরিত্র (বন্ধু, মানুষ/সমাজ) তৈরির নিয়ম নেই | 10.3, 11.6 |
| 7 | Scene 2-এর ৩৯ সেকেন্ড audio জুড়ে একই বাক্য; Voice তালিকায় সবই "not benchmarked" | TTS ঠিকই পড়েছে, কিন্তু ভাঙা text। কোনো বাংলা voice যাচাই হয়নি। সংখ্যা ("২টা") ও ইংরেজি শব্দ ("My Life, My Rules") পড়ার প্রস্তুতি নেই (Phase 3-এ "করা হয়নি" তালিকায়) | 12.1-12.4 |
| 8 | ১২:২০-র screenshot-এ "FFmpeg was not found on the server. Install it to generate audio."; Generate বাটন ধূসর | `.devcontainer` নেই। ১০:২৫-এ audio তৈরি হয়েছিল, তাই ধারণা: Codespace নতুন করে চালু হওয়ায় ffmpeg হারিয়েছে (log দেখে নিশ্চিত করা বাকি) | 9.2 |
| 9 | Video অংশে "No installed font can draw these subtitles..." | `assets/fonts/`-এ শুধু README, কোনো ফন্ট ফাইল নেই। তাই subtitle আলাদা track, অথচ setting-এ "Drawn into the picture" দেখায় | 9.3, 12.8 |
| 10 | Scene 1: রাস্তায় সোজা দাঁড়ানো চরিত্র; Scene 2: জঙ্গল/মাঠ; কোনো প্রাসঙ্গিক জিনিস নেই | `library.py`: 10 background, 10 prop (hut, boat, lantern... গ্রামকেন্দ্রিক), 3 pose (stand, walk, raised)। Keyword মেলানো "প্রথম মিললেই জয়"; কিছু না মিললে `field` ডিফল্ট; confidence বা সতর্কতা নেই। বসা, জানালা, টেবিল, ফোন, বই, ঘড়ি নেই | 11.x |
| 11 | Target 60 s, ফল 46 s | সময় voice দিয়ে ঠিক হওয়াই সঠিক নকশা। কিন্তু গল্প পড়তে কত লাগবে তার আগাম অনুমান ও সতর্কতা নেই | 10.5 |
| 12 | "Approved. Any edit withdraws the approval." ভাঙা storyboard-এও | Approve-এর আগে কোনো মান-যাচাই নেই | 9.5 |
| 13 | গল্পের শুরুতে `### My Life, My Rules` এবং তালিকার `*` চিহ্ন পড়ে আছে | Input পরিষ্কার করার ধাপ নেই | 9.4 |
| 14 | UI-তে model "qwen2.5:3b", অথচ default `qwen2.5:7b` | `.env`-এ বদলানো, কিন্তু ছোট model বাংলার জন্য অনুপযুক্ত তা কোথাও সতর্ক করে না | 9.7 |
| 15 | (কোড থেকে) 110 test skip; UI কখনো browser-এ খোলা হয়নি | ওই পরিবেশে fastapi/pydantic ছিল না; CI নেই | 9.6, 15 |

---

## 3. Reference ভিডিও বিশ্লেষণ (v2.2: আসল ভিডিও মেপে)

**পদ্ধতি ও সীমা:** আপনার পাঠানো mp4 ffmpeg দিয়ে মেপেছি (cut শনাক্ত, চলমান frame-এর হার, loudness, নীরবতা) এবং ৩-৬ সেকেন্ড পরপর frame ছক করে দেখেছি। **শুনতে পারিনি**, তাই কথা/music/SFX-এর গঠন, ভাষা ও উচ্চারণ নিশ্চিত নই। Cut-শনাক্তকরণ camera-নড়াচড়া ও ধীর dissolve কিছুটা ভুল গুনতে পারে, তাই সংখ্যাগুলো আনুমানিক। ফাইলগুলো কম-রেজোলিউশনের কপি (480x854 / 360x640), তাই ছবির মান বিচার করিনি, শুধু গঠন ও ছন্দ দেখেছি।

(নম্বর আপনার লিংকের ক্রমে: #1 প্যারাডক্সিক্যাল সাজিদ, #2 Inkora, #3 Free Fire।)

### 3.1 মাপা তথ্য

| মাপ | #1 সাজিদ | #2 Inkora | #3 Free Fire |
| --- | --- | --- | --- |
| দৈর্ঘ্য | 173 s | 72 s | 178 s |
| Frame | 360x640, কিন্তু আসল ছবি 16:9 (প্রায় 360x202), ওপর-নিচে কালো | 480x854 পুরো 9:16 | 480x854 পুরো 9:16 |
| fps | 30 | 30 | 30 |
| Cut সংখ্যা | ~12-25 (কালো পট্টি বাদ দিয়ে) | ~22 | ~39 |
| গড় shot | ~11-14 s | ~3.2 s (মাঝামাঝি 2.9 s) | ~4.5 s (মাঝামাঝি 3.4 s) |
| প্রতি মিনিটে cut | ~7-9 | ~18 | ~13 |
| চলমান frame | 67% | 95% | 99% |
| Loudness | -31.7 LUFS (খুব নিচু) | -14.0 LUFS | -8.8 LUFS, true peak +1.0 dBFS (অতি উচ্চ, clipping-সীমা পার) |
| নীরবতা | প্রায় নেই (0.4 s-এর বেশি মাত্র ৪টি) | নেই | নেই |

(নীরবতা প্রায় নেই মানে শব্দ টানা চলছে; কথা, music না SFX তা শুনে নিশ্চিত করিনি।)

### 3.2 Frame থেকে যা দেখলাম

**#2 Inkora (মজার, দ্রুত):**
- Flat vector, পাতলা outline, উজ্জ্বল রং। একই ঘর বার বার ফেরে (বসার ঘর দিনে ও রাতে, রান্নাঘর, শোবার ঘর, বাড়ির বাইরে দিনে ও রাতে)।
- প্রতিটি ঘর জিনিসে ভরা: জানালা (বাইরে চাঁদ/সূর্য), ল্যাম্প, গাছ, ছবি, সোফা, ঘড়ি, ক্যালেন্ডার, ফ্রিজ। চরিত্রের পায়ের নিচে একটি গালিচা/ellipse (গভীরতা বোঝাতে)।
- চরিত্রদের আলাদা চিহ্ন: ডোরাকাটা জামা ও টুপি, পুলিশের টুপি, গোঁফ, চুলের ফিতা।
- অভিব্যক্তি চোখ, ভুরু ও মুখে; আবেগের মুহূর্তে চরিত্র frame ভরে বড় (close-up), অন্য সময় wide।
- Speech bubble-এ ছোট প্রতীক (?, ?!, মাপার ফিতা)। নমুনা frame-এ burned subtitle দেখিনি।
- সময়ের পরিবর্তন fade/dissolve-এ (যেমন "SOLD" বোর্ডের দৃশ্য), বাকি মূলত hard cut।

**#3 Free Fire (আবেগী, সিনেমাটিক):**
- অনেক আলাদা জায়গা: গ্রামের পথ, ঘরের উঠান, রাতের রান্না (ধোঁয়া, আগুন), হাসপাতালের ঘর (IV, বিছানা), নদীর ঘাট ভোরে ও সূর্যাস্তে, ঘাটে ভিড়।
- রঙের gradient আকাশ, বড় সূর্য-চাকতি, ধোঁয়াশা/সাদা কুয়াশা, ভিড়ের silhouette, স্মৃতি/আধ্যাত্মিক মুহূর্তে ধূসর-সাদা চরিত্র।
- Wide shot (ছোট চরিত্র, বড় পরিবেশ) আর হঠাৎ close-up (চোখের জল) পাশাপাশি।
- মাথায় ঝুড়ি বহনের মতো সাংস্কৃতিক ভঙ্গি; কয়েকজন আলাদা বয়সের চরিত্র।
- নমুনা frame-এ burned subtitle দেখিনি।

**#1 সাজিদ (কথোপকথননির্ভর):**
- আসল ছবি 16:9, ভার্টিকাল frame-এর মাঝখানে কালো পট্টি দিয়ে বসানো; অর্থাৎ **সত্যিকারের 9:16 composition নয়**।
- ঘরের ভেতরের দৃশ্য (বইয়ের তাক, জানালা, কম্পিউটার, খোলা বই), ক্যাম্পাসের gate, শহরের skyline সন্ধ্যায়, মঞ্চ, ক্লাসরুম। চকবোর্ড ও কাগজে বাংলা লেখা ("তাকদির") ছবির অংশ হিসেবে।
- জায়গার ছোট লেবেল (ওপরের বাঁ কোণে) এবং নিচের বাঁ কোণে channel-এর নাম (watermark)।
- ক্যামেরা বেশিরভাগ স্থির, shot দীর্ঘ; চরিত্র কথা বলে। নিচু শব্দ-মাত্রা এই কপির দুর্বলতা, অনুকরণ নয়।

### 3.3 Target Style Spec (v2.2, মাপা তথ্য থেকে)

| বিষয় | মান |
| --- | --- |
| Format | পুরো 9:16 composition (16:9 ছবি ভার্টিকাল frame-এ বসানো নয়), 1080x1920, 30 fps |
| দৈর্ঘ্য | গল্পের স্বাভাবিক দৈর্ঘ্য (reference 72-178 s) |
| Cut হার | গল্পমূলক: প্রতি মিনিটে প্রায় 12-18; কথোপকথনমূলক: প্রায় 8, তবে framing বদলে |
| গড় shot | গল্পমূলক 3-4.5 s; কথোপকথনে সর্বোচ্চ ~10 s |
| চলমান frame | **≥ 90%** (#2: 95%, #3: 99%; স্থির #1: 67%)। সবসময় idle নড়াচড়া: চোখ পিটপিট, শরীর দোলা, ধীর camera drift |
| জায়গা | মোটামুটি ৭-৮টি আলাদা জায়গা, দিন/সন্ধ্যা/রাত রূপসহ; প্রতিটিতে ৮-১৫টি জিনিস এবং চরিত্রের নিচে ground marker |
| চরিত্র | ২-৬ জন + ভিড়/silhouette; প্রত্যেকের আলাদা চিহ্ন (টুপি, গোঁফ, ফিতা, জামার নকশা) |
| Style | Flat vector (আপনার সিদ্ধান্ত), তার ওপর #3-এর মতো gradient আকাশ ও আলো |
| অভিব্যক্তি | চোখ, ভুরু, মুখ; আবেগে close-up |
| Audio | Reference-এ টানা music/ambient bed + SFX; আমাদের ক্ষেত্রে Preset-ভেদে ঐচ্ছিক (কথোপকথন ও ইসলামিক-এ ডিফল্টে হালকা বা বন্ধ); চালু থাকলে loudness **-14 LUFS ±1, true peak ≤ -1 dBTP** (#2 -14.0; #3 অতি উচ্চ, #1 অতি নিচু, দুটোই এড়ানো) |
| Text | নমুনা frame-এ burned subtitle দেখিনি; তবে ছবির ভেতরের লেখা (চকবোর্ড, কাগজ, বোর্ড) ও জায়গার লেবেল আছে |
| Transition | মূলত hard cut; সময়/স্মৃতিতে fade, dissolve, সাদা fade |

### 3.4 Reference থেকে নতুন কাজ

| # | কাজ | কোন phase |
| --- | --- | --- |
| R1 | Idle নড়াচড়া সবসময় চালু; QA-তে "চলমান frame ≥ 90%" মাপা | 13.1, 13.7 |
| R2 | প্রতিটি জায়গার দিন/সন্ধ্যা/রাত রূপ (আকাশ, জানালার বাইরে, ল্যাম্পের আলো, tint বদলে): একই ঘর কম খরচে বহুবার | 11.5 |
| R3 | প্রতি জায়গায় ৮-১৫টি জিনিস আগে থেকে বসানো + চরিত্রের নিচে ground marker | 11.5 |
| R4 | চরিত্রের পরিচয়-চিহ্ন (টুপি, গোঁফ, ফিতা, ডোরাকাটা জামা) wardrobe slot-এ; মাথায় বহন ইত্যাদি ভঙ্গি | 11.6 |
| R5 | Close-up scale-in (আবেগে চরিত্র frame ভরে); চোখ/ভুরু/মুখে অভিব্যক্তি | 11.7, 13.1 |
| R6 | ভিড়ের silhouette, সূর্য-চাকতি, gradient আকাশ, কুয়াশা/সাদা fade (স্মৃতি-মুহূর্ত) | 11.5, 13.2 |
| R7 | ছবির ভেতরের বাংলা লেখা (`prop_text`: চকবোর্ড, কাগজ, বোর্ড), জায়গার লেবেল (`location_tag`), ঐচ্ছিক channel watermark (Template) | 13.3, 14 |
| R8 | Shot planner-এ cut-হারের লক্ষ্য ও framing-বৈচিত্র্য | 11.7 |
| R9 | Loudness লক্ষ্য -14 LUFS ±1, true peak ≤ -1 dBTP; clipping নয় | 12.x, 13.7 |
| R10 | সত্যিকারের 9:16 composition: ভার্টিকাল করে সাজানো background, চরিত্র বড় | 11.5 |
| R11 | Narration-এর নিচে music/ambient bed (ducking সহ), Preset অনুযায়ী চালু বা বন্ধ | 12.6, 16.1 |
| R12 | Subtitle **ডিফল্ট বন্ধ** (আপনার সিদ্ধান্ত); চালু করলে ছবিতে আঁকা; SRT সবসময় ডাউনলোডযোগ্য | 12.8, 14 |

### 3.5 আপনার উত্তর (v2.3) ও প্ল্যানে প্রভাব

| প্রশ্ন | আপনার উত্তর | প্রভাব |
| --- | --- | --- |
| কোন ধরন? | সব ধরন থাকবে, অপশন সহ; প্রথম পছন্দ কথোপকথন (সাজিদ) এবং ইতিহাস/ইসলামিক | Phase 16: Style Preset; Dialogue engine আগে; Islamic/History pack |
| কণ্ঠ ও শব্দ | Narration; প্রয়োজনে music ও SFX | Music/SFX ঐচ্ছিক, preset ভেদে ডিফল্ট আলাদা (16.1) |
| Subtitle | ডিফল্ট চালু নয়, চাইলে চালু | 12.8, R12 |

### 3.6 কপিরাইট সতর্কতা

Reference শুধু শৈলী ও ছন্দ বোঝার জন্য। তাদের চরিত্র, ছবি, music বা সংলাপ ব্যবহার করা যাবে না; নিজের চরিত্র ও নিজের asset দিয়ে বানাতে হবে।

---

## 4. v2 নকশা-সিদ্ধান্ত

| # | সিদ্ধান্ত | কেন |
| --- | --- | --- |
| D1 | **Narration ও dialogue = ব্যবহারকারীর লেখা হুবহু।** LLM কখনো বাংলা লিখবে না, অনুবাদ বা সংক্ষেপও করবে না | গল্প বদলে যাওয়া ও ভাঙা শব্দ বন্ধ হয় |
| D2 | **কোড কাঠামো ঠিক করে, LLM শুধু ট্যাগ বসায়** (ইংরেজি, ছোট JSON, প্রতি scene-এ আলাদা call) | ছোট model-ও ছোট ও সহজ কাজ নির্ভরযোগ্যভাবে করে |
| D3 | **বন্ধ শব্দভান্ডার (closed vocabulary):** LLM শুধু তালিকা থেকে id বাছে; না মিললে `unknown` + ইংরেজি note | "চুপচাপ ডিফল্ট" বন্ধ; ভুল ধরা যায় |
| D4 | **Scene Graph** হবে গল্প ও ছবির মাঝের একমাত্র চুক্তি (Appendix A) | Visual, voice, timeline সবাই একই তথ্য পড়ে |
| D5 | **Visual তিন স্তরে:** Tier 1 বড় SVG asset kit (অফলাইন, বিনামূল্যে); Tier 2 ঐচ্ছিক AI-generated background; Tier 3 পরে (AI character sheet) | সব গল্পের জায়গা বন্ধ তালিকায় ধরবে না; আবার ধারাবাহিকতাও দরকার |
| D6 | **দীর্ঘ কাজ সবই async job** (analyze, voice, visuals, render) | 504 ও "আটকে গেছে" বন্ধ |
| D7 | **পুনরুৎপাদনযোগ্য পরিবেশ:** `.devcontainer` + `doctor` স্ক্রিপ্ট | ffmpeg/ফন্ট হারানোর সমস্যা শেষ |
| D8 | **প্রতি ধাপে quality gate; Golden Story দিয়ে regression** | ভাঙা output Approve/Render হতে পারবে না |
| D9 | **Renderer = Remotion (শর্তসাপেক্ষ: আগে 9.8 spike পাস করতে হবে); FFmpeg fallback ও Preview হিসেবে থাকবে** | Motion, caption, transition, audio-স্তর React/SVG-তে সহজ; browser-এ সরাসরি preview সম্ভব। FFmpeg পথ GitHub-এ প্রমাণিত, তাই হঠাৎ ফেলা হবে না |
| D10 | **Rule 2 সংশোধন (নিশ্চিত):** Paid নয়; Free-tier ঐচ্ছিক provider (প্রথমে Groq); local fallback সবসময় | ছোট CPU-তে ভালো বাংলা বোঝা model চালানো কঠিন |
| D11 | **Voice = local-first;** ElevenLabs ঐচ্ছিক, ডিফল্ট বন্ধ | আপনার সিদ্ধান্ত; খরচ ও নির্ভরতা কমে |
| D12 | **Style Preset:** কথোপকথন (প্রথম), ইতিহাস/ইসলামিক, narrated cinematic, pantomime; সব মান বদলযোগ্য | আপনি সব ধরন চান; একই কাঠামোয় আলাদা ছন্দ |

### v2-এর আচরণ-নিয়ম (মূল প্ল্যানের Rule 1-12-এর সঙ্গে যোগ)

13. Narration/dialogue LLM-এর হাতে বদলাবে না।
14. কোনো asset না মিললে ডিফল্ট বসবে না; `unresolved` চিহ্ন দিয়ে user-কে দেখাতে হবে।
15. Validator ব্যর্থ হলে Approve ও Render বন্ধ (user "warning সহ approve" করতে পারবে, কারণসহ)।
16. 3-5 সেকেন্ডের বেশি লাগে এমন প্রতিটি কাজ background job; UI polling করে।
17. প্রতিটি বাইরের asset/font/music/SFX-এর license `assets/LICENSES.md`-এ লিখতে হবে।
18. প্রতিটি phase merge-এর আগে Golden Story চালিয়ে scorecard দেখাতে হবে।

---

## 5. নতুন Phase-সমূহ

ক্রম: **9 → 10 → 11 → 12 → 13 → 14**। Phase 15 (test ও Golden Story) Phase 9 থেকেই শুরু হয়ে সারাক্ষণ চলে। **Phase 16 (Style Preset ও Content Pack)** Phase 10-14-এর সঙ্গে সমান্তরালে চলে; কথোপকথন-অংশ (16.2) আগে।

---

### Phase 9: Stabilize (আগে মাটি শক্ত করা)

**লক্ষ্য:** 504 না আসা; পরিবেশ নতুন হলেও সব চালু; subtitle ছবিতে আঁকা; ভাঙা output আটকানো।

**9.1 Async job (504 শেষ করা)**
- `POST /api/projects/{id}/analyze-story` এখন `202` ও `job_id` ফেরত দেবে; কাজ background-এ চলবে।
- `GET /api/generation-jobs/{job_id}` ফেরত দেবে: `status`, `stage` (যেমন "বক্তা শনাক্ত", "scene 3/12"), `progress`, `message`, `error`।
- `generation_jobs` table আগেই আছে (status, attempts, error); সেটিই ব্যবহার হবে।
- Frontend প্রতি 2 সেকেন্ডে poll করবে, ধাপের নাম দেখাবে, **Cancel** বাটন থাকবে।
- Ollama call-এ `stream: true` (নীরব অপেক্ষা নয়), প্রতি ধাপের আলাদা timeout।
- ত্রুটির বার্তা হবে কারণসহ ("Ollama সাড়া দিচ্ছে না", "model লোড হচ্ছে") এবং কী করতে হবে সেটিও; কখনো শুধু "status 504" নয়।
- একই নিয়ম voice, visuals ও render-এর দীর্ঘ কাজেও খাটবে (render আগে থেকেই job)।
- ফাইল: `routers/storyboard.py`, `repositories/`, `apps/web/src/lib/api.ts`, `storyboard-view.tsx`।

**9.2 পুনরুৎপাদনযোগ্য পরিবেশ (ffmpeg হারানো বন্ধ)**
- `.devcontainer/devcontainer.json` + `scripts/setup.sh`: ffmpeg (libx264, aac, librsvg সহ), Python deps (`requirements-dev.txt`), Node, ফন্ট, piper (ঐচ্ছিক)।
- `postCreateCommand` একবার, `postStartCommand` প্রতিবার `doctor` চালাবে।
- `scripts/doctor.py` পরীক্ষা করবে: ffmpeg ও তার codec, ফন্ট, voices, LLM (Ollama বা provider) সাড়া, GitHub token/repo/workflow, disk, `.env`।
- UI-র উপরে **System check** প্যানেল: সবুজ/লাল, লাল হলে সমাধানের এক লাইন। (Generate বাটন ধূসর হলে কারণ সেখানেই দেখাবে।)
- `docs/codespaces.md`: ফোন থেকে Codespace চালু করে কী কী করতে হয় (ধাপে ধাপে)।

**9.3 বাংলা ফন্ট repo-তে যোগ**
- `assets/fonts/`-এ Noto Sans Bengali বা Hind Siliguri (দুটোই SIL OFL) এবং তার `OFL.txt`; license `assets/LICENSES.md`-এ।
- Render package-এ ফন্ট আগে থেকেই কপি হয় (Phase 5), তাই GitHub runner-ও ঠিক আঁকবে।
- Test: বাংলা যুক্তাক্ষর (স্ত, ক্ষ, দ্ব, ন্ত), ি-কার, ী-কার, ে-কার সহ একটি subtitle ছবিতে আঁকা; ফন্ট coverage check সবুজ।

**9.4 Input cleaner (`story_engine/clean.py`)**
- `###`, `**`, `*` তালিকা-চিহ্ন, বাড়তি ফাঁকা লাইন সরানো; অনুচ্ছেদের সীমা রাখা।
- প্রথম শিরোনাম লাইন (`### My Life, My Rules` ও বাংলা শিরোনাম) আলাদা `title` হিসেবে; narration-এ ঢুকবে না।
- অনুচ্ছেদ সংখ্যা ও অনুমান-দৈর্ঘ্য ব্যবহারকারীকে দেখানো।

**9.5 Approve gate**
- Phase 10-এর validator পাস না করলে Approve বন্ধ; কারণের তালিকা দেখাবে।
- "Warning সহ approve" বিকল্প থাকবে, তবে কারণ দেখিয়ে এবং স্পষ্ট নিশ্চিতকরণে।

**9.6 CI (`.github/workflows/ci.yml`)**
- `pip install -r requirements-dev.txt && pytest` (এবার skip হওয়া ~110 test-ও চলবে)।
- `npm ci && npm run build && npx tsc --noEmit`।
- প্রত্যাশা: fastapi/pydantic-এর প্রথম আসল চালনায় কিছু ভুল ধরা পড়বে; সেগুলো এই phase-এই ঠিক হবে।

**9.7 Config ও model সতর্কতা**
- `.env.example`-এ `OLLAMA_MODEL`-এর সঙ্গে নোট: 3B model বাংলা লেখার জন্য নয়, শুধু ইংরেজি ট্যাগের জন্য।
- UI-র model সূচকে এখন চালু model-এর নাম ও "বাংলা বোঝার জন্য উপযুক্ত/অনুপযুক্ত" ইঙ্গিত।

**9.8 Remotion spike (ঝুঁকি আগে মিটিয়ে নেওয়া)**

কেন: আপনি Remotion চান যদি ভালো হয়। "ভালো কি না" অনুমানে নয়, ছোট পরীক্ষায় ঠিক হবে। এই ফল Phase 11-এর asset-এর ফরম্যাটও ঠিক করে (React SVG component, নাকি এখনকার Python SVG), তাই Phase 11-এর আগে করতে হবে।

- `apps/video/` নামে ছোট Remotion project; input হবে `timeline.json` + audio + asset।
- ১০ সেকেন্ডের 1080x1920 test composition: (ক) বাংলা subtitle, Noto Sans Bengali ফন্টে, যুক্তাক্ষর ঠিক; (খ) SVG background; (গ) একটি চরিত্র-group-এর নড়াচড়া (position, rotate, blink) ও ঠোঁট-নড়া; (ঘ) আমাদের WAV narration + ducked music; (ঙ) দুটি scene-এর মাঝে transition।
- GitHub Actions-এ render (বর্তমান `render-video.yml`-এর পাশে নতুন workflow), Remotion-এর Chrome-সহ।
- মাপ ও রেকর্ড: render সময় (প্রতি সেকেন্ডের ভিডিওর জন্য কত সেকেন্ড), memory, artifact মাপ, Actions minutes।
- **পাস শর্ত (প্রস্তাবিত, মেপে ঠিক হবে):** বাংলা লেখা ঠিক আঁকা; audio ও frame সিঙ্ক ঠিক; ১ মিনিটের ভিডিও GitHub runner-এ মোটামুটি ৩০ মিনিটের মধ্যে ও memory-তে ব্যর্থ না হয়ে শেষ হয়।
- পাস করলে: Phase 11-এর asset React SVG component হিসেবে, Phase 13-এ Remotion renderer, Phase 14-এ Remotion `<Player>` দিয়ে browser-এ সরাসরি preview।
- ব্যর্থ বা খুব ধীর হলে: FFmpeg পথেই থাকা; ফল `Progress.md`-এ লেখা।
- **লাইসেন্স (যাচাই করেছি):** Remotion-এর Free License ব্যক্তি এবং ≤3 জনের for-profit সংস্থার জন্য, বাণিজ্যিক ব্যবহার ও automation সহ, কার্যকারিতায় কোনো কমতি নেই। দল বড় হলে Company License লাগবে। রিপোর্ট অনুযায়ী Remotion 5.0-এ license সামান্য বদলাবে, তাই আপগ্রেডের আগে আবার দেখা।

**9.9 Local TTS bake-off (ঝুঁকি আগে মিটিয়ে নেওয়া)**

কেন: voice এখন local-first, কিন্তু কোনো local বাংলা voice এখনও যাচাই হয়নি। Golden Story-র লাইন দিয়ে প্রার্থী মাপা হবে (বিস্তারিত 12.2); ফল দেখে Phase 12-এর voice-পরিকল্পনা চূড়ান্ত।

**গ্রহণ-মানদণ্ড (Acceptance):**
- Analyze শুরু করলে 2 সেকেন্ডের মধ্যে job id পাওয়া যায়; model যত ধীরই হোক 504 আসে না; অগ্রগতি দেখা যায়।
- Codespace নতুন করে বানালে হাতে কিছু install না করেই System check সবুজ।
- CI সবুজ, "skipped due to missing dependency" শূন্য।
- Subtitle **চালু করলে** বাংলা ঠিক আঁকা এবং render log-এ "burned" লেখা (ডিফল্টে বন্ধ)।
- Remotion spike-এর ফল (পাস/ব্যর্থ, সময়, memory) ও Local TTS bake-off-এর ফল-রিপোর্ট `Progress.md`-এ।

---

### Phase 10: Story Engine v2 (গল্প ঠিকভাবে ভাঙা)

**মূল নীতি:** কোড কাঠামো বানায়, LLM শুধু ট্যাগ বসায়। Narration হুবহু।

**10.1 Segmenter (কোড)**
- পরিষ্কার করা গল্প থেকে অনুচ্ছেদ, তারপর বাক্য (`।`, `?`, `!`) ধরে **beat** তৈরি।
- তালিকা (`*` দিয়ে লেখা প্রশ্নগুলো) একসঙ্গে একটি beat-গুচ্ছ।
- প্রতিটি beat-এ থাকে: `uid`, `text` (হুবহু), `kind` (narration / dialogue / quote), `source_range` (মূল লেখার কোথা থেকে কোথা)।

**10.2 Dialogue parser (কোড, আগে; LLM সহায়ক)**
- **Script mode (v2.3):** `নাম: সংলাপ` ফরম্যাটের লাইন সরাসরি সংলাপ, বক্তা = সেই নাম। লেবেলহীন লাইন = narrator। `[ ... ]`-এর ভেতরের লেখা শোনানো হয় না, এটি পরিচালকের নির্দেশ।
- **Inline hint:** `[জায়গা: লাইব্রেরি, সময়: বিকেল]`, `[জিনিস: বই, ল্যাপটপ]`, `[ভঙ্গি: রাফি চিন্তা করছে]`। এই hint LLM-এর অনুমানের ওপরে প্রাধান্য পায় (confidence 1.0); শব্দভান্ডারে না মিললে লাল চিহ্ন। "ঠিক জায়গা" নিশ্চিত করার সবচেয়ে নির্ভরযোগ্য পথ এটিই, আপনার হাতে।
- আগের `—` ও "বন্ধু বলল," ধরনের নিয়ম গদ্য-গল্পের জন্য থাকছে; Script mode-এ সেগুলো লাগে না।
- `—` দিয়ে শুরু হওয়া লাইন সংলাপ।
- আগের narration লাইনের ধরন ধরে বক্তা: "বন্ধু বলল," / "রাফি হেসে উত্তর দিল," / "রাফি কিছুক্ষণ চুপ থেকে বলল,"। নিয়ম: `<বক্তা> ... (বলল|উত্তর দিল|জিজ্ঞেস করল|বলে উঠল)[,।]`।
- ওই tag-লাইন narration থেকে বাদ যাবে কি না তা সেটিং (ডিফল্ট: বাদ, কারণ সংলাপ আলাদা কণ্ঠে বলা হবে এবং tag দুবার শোনানো অর্থহীন)।
- বক্তা শনাক্ত না হলে LLM-কে শুধু সেই লাইনের জন্য জিজ্ঞেস, নইলে `narrator`।
- নামহীন চরিত্র ("বন্ধু") স্বয়ংক্রিয়ভাবে চরিত্র-তালিকায় যোগ।

**10.3 Stage 1: Story Card (একটি ছোট LLM call, ইংরেজি আউটপুট)**
- Input: পুরো গল্প। Output: `title_en`, `logline`, `setting` (দেশ, যুগ, শহর/গ্রাম), `tone`, `characters[]` (`id`, `name_bn`, `name_en`, `gender`, `age_group`, বন্ধ তালিকা থেকে চেহারার ট্যাগ: hair, skin, wardrobe, accessories), `groups[]` (ভিড়/সমাজ, দর্শক ইত্যাদি)।
- বাংলা নাম শুধু গল্প থেকে কপি; LLM নতুন বাংলা লেখে না।
- বন্ধ তালিকার বাইরের মান বাতিল ও আবার চাওয়া।

**10.4 Stage 2: Scene Director (প্রতি scene-গুচ্ছে আলাদা call)**
- প্রতি call: ৩-৫টি beat + আগের scene-এর সারাংশ (ধারাবাহিকতার জন্য) + Story Card।
- Output: Scene Graph-এর ট্যাগ-অংশ (Appendix A): `location`, `time_of_day`, `weather`, `props[]`, `characters_present`, `pose`, `expression`, `emotion`, `shot`, `camera`, `metaphor`, `overlays`, `sfx`, `music_mood`।
- Prompt নমুনা: Appendix B।
- Output ছোট (কয়েক লাইনের JSON), তাই ছোট model-ও পারবে। Repetition-এর সুযোগ কমে।

**10.5 Scene গোছানো ও সময়-পরিকল্পনা (কোড)**
- Beat-গুলোকে scene-এ জড়ো করা: জায়গা, সময় বা মূল কাজ বদলালে নতুন scene।
- নিয়ম: scene দীর্ঘ হলে (বেশি বাক্য) একাধিক **shot**-এ ভাগ (বিভিন্ন framing); প্রতি shot মোটামুটি 2.5-6 s।
- **আগাম অনুমান:** প্রতি voice-এর `chars/second` মাপা হবে প্রথম audio থেকে (বা ডিফল্ট মান থেকে), তারপর গল্পের সম্ভাব্য দৈর্ঘ্য দেখানো। যেমন: "এই গল্প স্বাভাবিক গতিতে ~X সেকেন্ড; আপনার target 60 s।"
- বিকল্প (ব্যবহারকারীর বাছাই): (ক) স্বাভাবিক দৈর্ঘ্য মেনে নেওয়া (**ডিফল্ট ও সুপারিশ**), (খ) নিজে ছেঁটে দেওয়া, (গ) Condense mode (10.9)।
- সুপারিশ: scene সংখ্যা ন্যূনতম `ceil(সম্ভাব্য দৈর্ঘ্য / 6 s)`।

**10.6 Validators (কোড, LLM ছাড়া)**

| Validator | কী দেখে | ব্যর্থ হলে |
| --- | --- | --- |
| Coverage | সব scene-এর narration + dialogue জুড়লে মূল লেখার সঙ্গে ≥98% মেলে, একই ক্রমে | কোড দিয়ে মেরামত; LLM-কে নয় |
| Repetition | একই বাক্য ≥2 বার; n-gram পুনরাবৃত্তির হার সীমা পার | scene আবার (শুধু সেটি) |
| Script | বাংলা শব্দের ভেতরে ল্যাটিন অক্ষর ("নিwebtokenমম" ধরনের); ইংরেজি field-এ বাংলা অক্ষর | ওই call আবার |
| Vocabulary | সব id বন্ধ তালিকায় আছে | আবার; তারপর `unknown` + flag |
| Speakers | প্রতি সংলাপের বক্তা `characters_present`-এ | কোড দিয়ে যোগ |
| Scene count | ন্যূনতম সংখ্যার নিচে নয় | ভাগ করা |
| ID integrity | `uid` অনন্য, ক্রম ঠিক | কোড দিয়ে ঠিক |

- ব্যর্থ অংশই আবার চাওয়া হবে (পুরো গল্প নয়)। দুবার ব্যর্থ হলে নিরাপদ ডিফল্ট + "review দরকার" চিহ্ন।

**10.7 Ollama সেটিং (`llm/ollama.py`)**
- `repeat_penalty` (যেমন 1.1-1.2 থেকে শুরু, মেপে ঠিক করা), `num_predict` (প্রতি call-এর উত্তরের সীমা), `stop`, `keep_alive`, `temperature` 0.2-0.4।
- Streaming; আংশিক JSON নয়, শেষে একবার validate।
- Model নির্দেশিকা: ছোট model (3B) = শুধু ইংরেজি ট্যাগ; বাংলা লেখা/বোঝা কঠিন হলে বড় model বা 10.8-এর provider।

**10.8 LLM provider adapter (Groq প্রথম)**
- `LLMClient` interface আগেই আছে। নতুন: `groq` provider, OpenAI-সামঞ্জস্যপূর্ণ endpoint (`https://api.groq.com/openai/v1`)।
- Key শুধু `.env`/Codespaces secret-এ (`GROQ_API_KEY`), repo-তে নয়। Model-এর নাম কনফিগারে (`GROQ_MODEL`), কোডে বাঁধা নয়, কারণ তালিকা বদলায়।
- **যাচাই করা তথ্য:** Groq-এর Free tier-এ credit card লাগে না; তবে rate limit আছে এবং তা organization ও model অনুযায়ী আলাদা। সঠিক সংখ্যা আপনার account-এর limits পাতায় দেখতে হবে। (তৃতীয় পক্ষের তালিকায় যে সংখ্যা দেখেছি তা নিশ্চিত নয়, তাই এখানে লিখলাম না।)
- **Model বাছাই:** Groq-এ যে model আছে তার মধ্যে বাংলা বোঝে এমন দু-তিনটি Golden Story দিয়ে scorecard-এ মেপে সেরাটি ডিফল্ট। (LLM শুধু বাংলা পড়ে ইংরেজি ট্যাগ দেয়, বাংলা লেখে না, তাই কাজটা তার জন্য তুলনামূলক সহজ।)
- **কোটা সাশ্রয়:** একটি গল্পে মোট call প্রায় 1 + (beat সংখ্যা ÷ 3-5); ক্রমানুসারে (parallel নয়) চালানো; `429` পেলে `retry-after` অনুযায়ী অপেক্ষা ও backoff; ফল hash দিয়ে cache, যাতে পুনরায় চালালে কোটা খরচ না হয়।
- JSON আউটপুটের জন্য `response_format`/schema সমর্থন model ভেদে আলাদা হতে পারে: যাচাই করে না পেলে prompt-এ JSON-only নির্দেশ ও আমাদের নিজস্ব validator-এ নির্ভর।
- Fallback শৃঙ্খল: Groq, তারপর local Ollama। Rate limit শেষ হলে UI-তে কারণসহ জানানো।
- **গোপনীয়তা:** Groq ব্যবহার করলে গল্পের লেখা Groq-এ যায়; UI-তে স্পষ্ট চিহ্ন। তাদের ডেটা-নীতি আপনি একবার দেখে নেবেন।
- ভবিষ্যতে অন্য provider যোগ করতে একই adapter যথেষ্ট।

**10.9 Condense mode (ঐচ্ছিক, ডিফল্ট বন্ধ)**
- শুধু শক্তিশালী model থাকলে; গল্প ছোট করতে হলে। প্রতি condensed লাইন `source: condensed` চিহ্নিত; ব্যবহারকারী প্রতিটি পড়ে অনুমোদন করবে। ছোট model-এ নিষিদ্ধ।

**গ্রহণ-মানদণ্ড (Golden Story, অংশ 6):**
- Coverage = 100%; repeated বাক্য = 0; ভাঙা (ল্যাটিন-মেশানো) বাংলা শব্দ = 0।
- Scene সংখ্যা ন্যূনতম সীমার ওপরে (দৃশ্যমান অংশেই ~১৪টি beat-গুচ্ছ আশা করা হয়)।
- সংলাপের সব লাইনের বক্তা সঠিক; "বন্ধু" চরিত্র আছে।
- কোনো scene গল্পে নেই এমন জায়গা/ঘটনা বসায়নি (হাতে মিলিয়ে দেখা)।

---

### Phase 11: Scene Graph, Asset Kit ও Visual Resolver (সঠিক ছবির মূল কাজ)

**লক্ষ্য:** প্রতি scene-এ গল্পের সঠিক জায়গা, চরিত্র, ভঙ্গি ও জিনিসপত্র।

**11.1 Scene Graph v1**
- Pydantic ও TypeScript schema (Appendix A); Phase 4-এর `composition` এর সঙ্গে মেলানো, ভেঙে ফেলা নয়: পুরোনো composer নতুন graph পড়ে আঁকবে।
- `uid` (স্থিতিশীল id) আলাদা, `order` আলাদা: এতেই scene যোগ/মোছা/ক্রম বদল সম্ভব হবে (Phase 14)।
- **Asset-এর ফরম্যাট** 9.8-এর ফলের ওপর নির্ভর করে: Remotion পাস করলে প্রতিটি background/prop/pose হবে React SVG component (একটাই উৎস, preview ও render দুটোতেই); ব্যর্থ হলে এখনকার Python SVG।

**11.2 বন্ধ শব্দভান্ডার (`assets/vocab/*.json`, দ্বিভাষিক)**
- প্রতি এন্ট্রি: `id`, `label_en`, `synonyms_en[]`, `synonyms_bn[]`, `tags[]`, `time_of_day_ok[]`।
- ফাইল: `locations.json`, `props.json`, `poses.json`, `expressions.json`, `wardrobe.json`, `metaphors.json`, `sfx.json`।
- Prompt-এ এই তালিকা স্বয়ংক্রিয়ভাবে ঢোকে; নতুন asset যোগ হলে তালিকাও বাড়ে।

**11.3 Resolver (confidence সহ)**
- বর্তমান "তালিকার ক্রমে প্রথম মিললেই জয়" বাদ। নতুন: সব প্রার্থীকে নম্বর দেওয়া (tag মিল, synonym মিল, বাংলা/ইংরেজি, সময়ের উপযুক্ততা)।
- ফল: `{id, confidence, alternatives[]}`। `confidence < 0.6` হলে `unresolved`।
- `DEFAULT_BACKGROUND = "field"`-এর চুপচাপ ব্যবহার বন্ধ।

**11.4 Coverage Report (UI)**
- প্রতি scene-কার্ডে: জায়গা ও জিনিসের chip, confidence রং (সবুজ/হলুদ/লাল)।
- লাল হলে এক ট্যাপে বিকল্প বাছা, নিজের ছবি আপলোড (আগেই আছে) বা Tier 2-এ generate।
- সব লাল না মেটা পর্যন্ত Approve বন্ধ (9.5)।

**11.5 Asset Kit v1 (SVG, কোডে আঁকা, license নিজের)**

ন্যূনতম তালিকা (Appendix C-তে বিস্তারিত):
- **জায়গা ~30:** শোবার ঘর (জানালা/টেবিল/বিছানা সহ, দিন ও রাত), বসার ঘর, রান্নাঘর, ক্লাসরুম, স্কুল-মাঠ, বিশ্ববিদ্যালয় ক্যাম্পাস, অফিস, চায়ের দোকান, রাস্তা (দিন/রাত), ছাদ, পার্ক, বাসস্টপ, বাজার, গ্রামের উঠান, ধানক্ষেত, নদীর ঘাট, মসজিদের সামনে, হাসপাতাল, লাইব্রেরি, ক্যাফে ইত্যাদি।
- **জিনিস ~100:** জানালা, বিছানা, টেবিল, চেয়ার, laptop, বই, খাতা, কলম, মোবাইল, চায়ের কাপ, ঘড়ি (রাত ২টা), ল্যাম্প, পর্দা, ব্যাগ, সার্টিফিকেট, সুটকেস, বাস, রিকশা, CNG, গাছ, ফুল, পতাকা, আয়না ইত্যাদি। বর্তমান 10টি (hut, boat, lantern...) থাকবে।
- **Metaphor দৃশ্য ~12:** ভিড়ের silhouette + speech bubble ("মানুষ কী বলবে?"), দুই-ভাগ হওয়া রাস্তা, একই পথে হাঁটা সারি, puppet-এর সুতো, মুখোশ ও মঞ্চ, ফাঁকা খাতা, দেয়ালঘড়ি, শিকল, সিঁড়ি, সূর্যোদয়, আয়না।
- **Pose 14+:** দাঁড়ানো, বসা (চেয়ার), বসা (মেঝে), জানালার পাশে বসে তাকানো, হাঁটা (পাশ থেকে), দৌড়ানো, কথা বলার অঙ্গভঙ্গি, আঙুল তোলা, চিন্তা (থুতনিতে হাত), হাত গোটানো, হাসা, কাঁদা, কাঁধ ঝাঁকানো, পেছন ফেরা, লেখা/টাইপ করা, ফোন ধরা।
- **Expression 15:** বর্তমান 10টি + pensive, tired, worried, proud, smile। (Emotion enum-ও বাড়বে।)
- **Facing:** front, three-quarter, side, back।
- **Reference থেকে (3.4):** প্রতি জায়গার দিন/সন্ধ্যা/রাত রূপ (R2); প্রতি জায়গায় ৮-১৫টি জিনিস ও ground marker (R3); ভিড়ের silhouette, সূর্য-চাকতি, gradient আকাশ (R6); ভার্টিকাল 9:16 composition (R10)।
- **অগ্রাধিকার (v2.3):** (১) কথোপকথনের জায়গা: পড়ার ঘর/study room, ক্লাসরুম (চকবোর্ড), লাইব্রেরি, ক্যাম্পাস ও gate, মঞ্চ, শহরের skyline; (২) ইসলামিক/ইতিহাস pack (16.3); (৩) `my life my rules`-এর জায়গা; (৪) সাধারণ আধুনিক জীবন, গ্রামীণ/লোককাহিনি।

**11.6 Character Studio**
- **Character sheet:** সামনে, পাশ, পেছন, ১৫টি expression একসঙ্গে দেখা; "এই চরিত্র সব scene-এ একই" যাচাই।
- **Wardrobe slot:** চুল (ধরন, রং), ত্বকের রং, চশমা, দাড়ি, টুপি, পোশাক (টি-শার্ট, শার্ট, পাঞ্জাবি, স্কুল-ইউনিফর্ম, শাড়ি, হিজাব...), জুতো, হাতের জিনিস (ফোন, বই, কাপ)।
- Bible থেকে চেহারায় ম্যাপ করার সময় বন্ধ তালিকা ও বাংলা/ইংরেজি synonym; না মিললে `unresolved`, ডিফল্ট চেহারা নয়।
- **Extras:** "মানুষ/সমাজ" = silhouette ভিড়; নামহীন চরিত্র আলাদা রঙের সাধারণ চেহারা।
- Rig বাড়ানো: পাশ-মুখ (profile), বসা শরীর, হাতে জিনিস ধরার slot। এটি বড় কাজ, তাই ধাপে: (ক) বসা ও থুতনিতে হাত, (খ) পাশ থেকে হাঁটা, (গ) পেছন ফেরা।

**11.7 Shot planner**
- Scene-এর beat দৈর্ঘ্য দেখে ১-৩টি shot: wide (জায়গা দেখানো), medium (চরিত্র + জিনিস), close-up (মুখ/আবেগ)।
- ন্যূনতম shot 2.5 s; একটানা 6 s-এর বেশি একই framing নয়।
- Storyboard-এ shot-গুলো ছোট thumbnail-এ।

**11.8 Tier 2: ঐচ্ছিক AI Background (ডিফল্ট বন্ধ)**
- v2.1 নোট: Groq-এর ছবি বানানোর কোনো সেবা যাচাইয়ে পাইনি, তাই এটি Groq দিয়ে হবে না। আলাদা provider লাগবে; সিদ্ধান্ত স্থগিত, ডিফল্ট বন্ধ থাকছে।
- `ImageProvider` adapter: Free-tier image API বা (GPU থাকলে) local diffusion। **Codespaces-এ GPU নেই, তাই local diffusion সেখানে চলবে না।**
- Style-lock prompt টেমপ্লেট: "flat 2D vector illustration, ..., no text, no people" + scene-এর `location`, `time_of_day`, `props`; এক project-এ একই style ও seed-ভিত্তি।
- ফল cache (hash দিয়ে) ও `source: generated` চিহ্ন; পাইপলাইনের কোনো ধাপ এর ওপর নির্ভর করবে না; ব্যর্থ হলে library।
- ব্যবহারের আগে provider-এর license, কোটা ও বাণিজ্যিক শর্ত যাচাই; `assets/LICENSES.md`-এ রেকর্ড।
- সীমা: শুধু background; চরিত্র নয় (consistency নিশ্চিত নয়)।

**11.9 License register:** `assets/LICENSES.md`: প্রতিটি ফন্ট, music, SFX, বাইরের ছবির উৎস, license, URL।

**গ্রহণ-মানদণ্ড:**
- Golden Story-র প্রতিটি scene-এর জায়গা ও মূল জিনিস অংশ 6-এর তালিকার ≥90% মেলে।
- Silent fallback শূন্য: অমিল হলে লাল চিহ্ন।
- একই চরিত্র সব scene-এ একই চেহারা (hash দিয়ে test)।
- যেকোনো asset ≤3 ট্যাপে বদলানো যায়।

---

### Phase 12: Voice ও Sound v2

**12.1 TTS text prep (`voice_engine/text.py` বাড়ানো)**
- বাংলা সংখ্যা ও সময় পড়ার মতো করা ("রাত ২টা" থেকে "রাত দুইটা"), তারিখ, শতাংশ।
- ইংরেজি শব্দ ("My Life, My Rules"): নীতি ঠিক করা: ইংরেজি voice-এ পড়া, নাকি বাংলা উচ্চারণে লেখা ("মাই লাইফ, মাই রুলস")। সেটিং হবে, ডিফল্ট বাংলা উচ্চারণ।
- **Pronunciation dictionary** `models/pronunciation.bn.json` (ব্যবহারকারী সম্পাদনযোগ্য): শব্দ থেকে উচ্চারণ-বানান।
- Markdown চিহ্ন, `—`, ড্যাশ ইত্যাদি TTS-এ যাওয়ার আগেই সাফ (9.4-এর সঙ্গে)।

**12.2 Local TTS bake-off ও Voice যাচাই (এখন কোনো voice-ই "verified" নয়)**

নীতি: **main = local।** ElevenLabs ঐচ্ছিক, ডিফল্ট বন্ধ, শুধু বাছাই করা লাইনে (credit সীমা দিয়ে)।

- **Bake-off:** Golden Story থেকে একই ৫-৬টি লাইন (সংলাপ, প্রশ্ন, সংখ্যা, ইংরেজি শব্দসহ) প্রতিটি প্রার্থীতে তৈরি করে মাপা:
  - গতি: Codespace CPU-তে real-time factor (১ সেকেন্ড audio বানাতে কত সেকেন্ড)।
  - উচ্চারণ-ভুল কটি (আপনি শুনে গুনবেন)।
  - স্বাভাবিকতা ১-৫ নম্বর (আপনি দেবেন)।
  - Memory ও disk; license।
- **প্রার্থী (প্রতিটির license ব্যবহারের আগে model card-এ দেখে নিতে হবে):**
  - **Piper `bn_BD` (google, medium):** অফলাইন, হালকা, ইতিমধ্যে যুক্ত; মান শুনে ঠিক হবে।
  - **AI4Bharat Indic Parler-TTS:** বাংলাসহ ২০টি ভারতীয় ভাষা সমর্থনের কথা তাদের পাতায় আছে; caption দিয়ে কণ্ঠের ধরন (লিঙ্গ, গতি) নিয়ন্ত্রণ করা যায়, যা বহু-কণ্ঠের জন্য কাজে লাগবে। মডেল বড় (প্রায় ৮৮ কোটি parameter, একটি গবেষণাপত্রের হিসাব), তাই Codespace CPU-তে কত ধীর তা মেপে দেখতে হবে। বাংলা-বিশেষ fine-tune সম্প্রদায়ের তৈরি আছে; তাদের মান ও license যাচাই বাকি।
  - **IndicF5:** মান ভালো বলে রিপোর্ট আছে, কিন্তু weights gated এবং একটি তৃতীয়-পক্ষ সূত্রে বাণিজ্যিক ব্যবহারে সীমাবদ্ধতার কথা আছে। মূল model card-এ দেখে নিশ্চিত না হওয়া পর্যন্ত বাণিজ্যিক ভিডিওতে নয়।
  - **Meta MMS (বাংলা):** license CC-BY-NC (Phase 3-এ যাচাই করা), তাই শুধু অবাণিজ্যিক পরীক্ষায়।
- **ভারী model-এর জন্য বিকল্প:** Codespace CPU খুব ধীর হলে TTS আলাদা GitHub Actions workflow (`generate-voice.yml`, হাতে চালানো, ফল artifact) হিসেবে চালানো; এতে Actions minutes খরচ হবে, তাই আগে মাপা।
- **Voice test (UI):** Golden Story-র ৩টি বাক্য প্রতি voice-এ বাজিয়ে শোনানো; আপনি ১-৫ নম্বর দেবেন; ≥৪ হলে `verified`।
- অন্য provider (Azure, Google Cloud TTS, `edge-tts`) এই মুহূর্তে বাদ; local ব্যর্থ হলে পরে ভাবা হবে।
- নতুন provider মানে নতুন adapter (`tts/` interface আগেই প্রস্তুত)।

**12.3 Voice cast (বহু-কণ্ঠ)**
- Narrator, প্রধান চরিত্র, বন্ধু, ভিড়: Story Card-এর `gender`/`age_group` থেকে স্বয়ংক্রিয় প্রস্তাব, ব্যবহারকারী বদলাতে পারবে।
- কমপক্ষে narrator ও প্রতিটি প্রধান বক্তা আলাদা voice।
- Local-এ একাধিক কণ্ঠ কঠিন হতে পারে (Piper-এ হয়তো একটিই বাংলা voice)। উপায়: Indic Parler-TTS-এর caption-ভিত্তিক কণ্ঠ; না হলে ffmpeg-এ pitch/গতি বদলে আলাদা করা (মান কমার ঝুঁকি আছে, শুনে ঠিক করুন)।

**12.4 Audio QA gate (প্রতি লাইনে)**
- `chars/second` ওই voice-এর স্বাভাবিক হারের ±35%-এর মধ্যে (অনেক বেশি লম্বা = পুনরাবৃত্তি/ভাঙা, অনেক ছোট = কাটা)।
- নীরবতার অনুপাত, clipping, loudness।
- ব্যর্থ হলে একবার auto-regenerate, তারপর লাল চিহ্ন; সব লাল না মেটা পর্যন্ত render-এ সতর্কতা।
- `±35%` একটি প্রারম্ভিক মান; আসল voice-এ মেপে ঠিক হবে।

**12.5 ছন্দ (pacing)**
- অনুচ্ছেদের শেষে দীর্ঘ বিরতি, প্রশ্নের পর ছোট বিরতি, `...`-এ ফিকে হওয়া। (Contextual emotion model আছে; আসল voice-এ কেমন শোনায় যাচাই বাকি।)

**12.6 Music (শুধু CC0)**
- এখনকার সিন্থেটিক pad-এর বদলে `assets/music/`-এ বাস্তব track; mood অনুযায়ী (reflective, tense, hopeful, uplifting)।
- **উৎস (প্রতিটি track-এর license-পাতা আলাদা করে দেখে নিতে হবে):**
  - FreePD: সূত্র অনুযায়ী CC0/public domain; attribution লাগে না। প্রথম পছন্দ।
  - Free Music Archive: license মেশানো (বেশিরভাগ CC-BY, অল্প অংশ CC0); **CC0 ফিল্টার** দিয়ে বাছা।
  - OpenGameArt, Internet Archive/Musopen (public domain রেকর্ডিং): license-পাতা দেখে।
  - **এড়ানো:** Incompetech/Kevin MacLeod (CC BY, credit দিতে হয়, CC0 নয়), YouTube Audio Library, Pixabay (সাধারণত নিজস্ব Pixabay license, CC0 নয়: track ধরে ধরে দেখা)।
- **ফোন থেকে সহজ পথ:** `assets/sources.json` (track-এর নাম, URL, license, সংগ্রহের তারিখ) + `scripts/fetch_assets.py`: Codespace-এ চালালে ফাইল নামিয়ে `assets/music/`-এ রাখে এবং `manifest.json` ভরে। ফোনে হাতে ডাউনলোড-আপলোড লাগবে না। তালিকা Codespace-এ web access থাকা অবস্থায় আমি বানিয়ে দেব; আপনি শুনে অনুমোদন করবেন।
- `assets/music/manifest.json`: ফাইল, mood, দৈর্ঘ্য, license, উৎস-URL, license-পাতার তারিখ। Manifest-এ CC0 প্রমাণ না থাকলে track ব্যবহার হবে না।
- Narration চলার সময় ducking আছে (Phase 5)। Music/ambient bed Preset অনুযায়ী চালু বা বন্ধ, আপনার ঐচ্ছিক (R11); চালু থাকলে loudness লক্ষ্য -14 LUFS (R9)।

**12.7 SFX**
- `assets/sfx/` + `manifest.json` (একই নিয়ম: শুধু CC0)। উৎস: Freesound (CC0 ফিল্টার), OpenGameArt (CC0); `assets/sources.json` ও `fetch_assets.py` একই।
- Scene Graph-এর `sfx[]` থেকে বসানো: ঘড়ির টিকটিক, দরজা, পায়ের শব্দ, ফোনের কম্পন, কিবোর্ড, ভিড়ের গুঞ্জন, হাসি, বাতাস, শহরের দূরের শব্দ, transition-এ whoosh।
- SFX narration ঢাকবে না: মাত্রা ও ducking সীমা।

**12.8 Subtitle**
- **ডিফল্ট বন্ধ** (আপনার সিদ্ধান্ত)। প্রতি project-এ এক ট্যাপে চালু; **SRT ফাইল সবসময় ডাউনলোডযোগ্য** (বন্ধ থাকলেও)।
- চালু করলে ছবিতে আঁকা (9.3-এর ফন্ট), safe zone মেনে (নিচের ~20% ও ডান পাশ খালি)।
- শব্দ-ধরে highlight: Local TTS সাধারণত শব্দ-সময় দেয় না। তাই (ক) audio-র ওপর forced alignment (local tool; যাচাই বাকি), না হলে (খ) অক্ষর-অনুপাতে ভাগ। Remotion-এ শব্দ ধরে highlight আঁকা তুলনামূলক সহজ।
- সংলাপে বক্তার নাম/রং ঐচ্ছিক।

**গ্রহণ-মানদণ্ড:**
- কমপক্ষে একটি **local** voice `verified` (আপনার শোনা)।
- Golden Story-র প্রতি লাইন QA পাস; ভাঙা/পুনরাবৃত্ত audio শূন্য।
- নারেটর ও দুই চরিত্রের কণ্ঠ আলাদা শোনা যায়।
- Music ও SFX-এর প্রতিটি CC0 এবং license-প্রমাণসহ manifest-এ।

---

### Phase 13: Remotion Renderer, Motion ও Video Polish

**13.0 Remotion renderer (9.8 পাস করলে)**
- `apps/video/` সম্পূর্ণ composition: Scene Graph/`timeline.json` পড়ে scene, shot, চরিত্র, prop, overlay, caption, audio-স্তর (narration, music, SFX, ducking) আঁকা ও বাজানো।
- Python backend অপরিবর্তিত (গল্প, voice, timeline); Remotion শুধু render করে। Interface: `timeline.json` + asset + audio।
- GitHub Actions workflow-তে Remotion render; progress বর্তমান ব্যবস্থায় পড়া (Phase 6-এর মতো)।
- **Migration:** পাশাপাশি দুই renderer চলবে; Golden Story-তে দুটির ফল তুলনা করে তবেই ডিফল্ট বদলানো। FFmpeg পথ fallback ও দ্রুত Preview হিসেবে থাকবে।
- Subtitle ও caption এখন Remotion-এ (Chrome-এর text shaping), 9.3-এর ফন্ট ব্যবহার করে।
- 9.8 ব্যর্থ হলে এই ধাপ বাদ; 13.1 থেকে FFmpeg পথেই।

**13.1 Motion:** (আগে) সবসময় idle নড়াচড়া চালু: চোখ পিটপিট, শরীর দোলা, ধীর camera drift। Reference-এ ৯৫-৯৯% frame চলমান। তারপর: প্রবেশ/প্রস্থান (পাশ থেকে হেঁটে আসা), বসার সময় ছোট ওঠানামা, হাত নাড়া, মাথা ঘোরানো; Phase 7-এর rig-এর ওপর। প্রতি shot-এ একটি camera move (ধীর zoom/pan), parallax আরও স্তর (আকাশ, দূর, মাঝ, সামনে)।
**13.2 Emotion effect:** ভয়ে সামান্য কাঁপুনি, বিষণ্ণতায় ধূসর tint, আশায় আলো বাড়া; রাতের ঘরে জানালার আলো; বৃষ্টি/কুয়াশা (আছে)।
**13.3 Overlay:** thought bubble (প্রশ্নচিহ্ন), speech bubble pop, শিরোনাম কার্ড (যেমন "My Life, My Rules"), ভিড়ের উপর ভাসমান বাক্য।
**13.4 Transition:** fade/dissolve/slide/cut (আছে) + whip/zoom-through; transition-এ SFX।
**13.5 Hook ও ending:** প্রথম ৩ সেকেন্ডে প্রশ্ন বা শক্তিশালী দৃশ্য; শেষে ধীর fade ও স্পষ্ট ক্লোজ (বার্তা-কার্ড)।
**13.6 Render সময় মাপা:** আগের মাপ: 11 s-এর 1080p ভিডিও এক core-এ 49 s। GitHub-এ ১ মিনিটের ভিডিওর আসল সময় ও minutes ব্যবহার মাপো ও `Progress.md`-এ লেখো; Preview (360p) দিয়ে ছোট পরীক্ষা।
**13.7 Auto QA রিপোর্ট (render-এর পরে):** ffprobe (দৈর্ঘ্য, codec, মাপ), loudness (-14 LUFS ±1, true peak ≤ -1 dBTP), চলমান-frame হার (≥ 90%), কয়েকটি frame নমুনা (সব-কালো/সব-সাদা নয়, subtitle পিক্সেল আছে), "burned" নিশ্চিত, scene-সংখ্যা ও দৈর্ঘ্য মিলল কি না।

**গ্রহণ-মানদণ্ড:** Golden Story থেকে 9:16 ভিডিও, Appendix D-র স্কোর ≥8/10; render সময় মাপা ও লেখা।

---

### Phase 14: Editor UX (ফোন-প্রথম)

- **Remotion `<Player>` দিয়ে সরাসরি preview (9.8 পাস করলে):** scene বদলালে render ছাড়াই browser-এ নড়াচড়াসহ দেখা: ফোনের জন্য বড় সুবিধা।
- **Wizard stepper:** Story, Storyboard, Voice, Visuals, Video: প্রতি ধাপে অবস্থা-বিন্দু; পরের ধাপ বন্ধ হলে কারণ।
- **Scene যোগ/মোছা/ক্রম বদল:** `uid` + `order` (11.1) দিয়ে, voice/visual/hash ভাঙবে না। (Phase 4-এ বাদ যাওয়া কাজ।)
- **Scene কার্ড:** preview ছবি, narration, ট্যাগ chip, confidence রং, shot তালিকা, এক ট্যাপে "এই scene আবার"।
- **Storyboard diff:** "গল্প বনাম scene" পাশাপাশি; কোন অংশ কোন scene-এ গেল রঙ দিয়ে।
- **ফোনের জন্য:** বড় ট্যাপ লক্ষ্য, ভাঁজ করা অংশ, দীর্ঘ লেখা সরু অংশে ভাঙা।
- **ত্রুটি প্যানেল:** কারণ + করণীয়; log "Show details"-এ।
- Timeline Editor: পরে; আপাতত shot-দৈর্ঘ্য স্লাইডার।
- Template: "Vertical short" template-এ নতুন ডিফল্ট (subtitle, safe zone, 30 fps, music mood)।
- **UI কখনো browser-এ যাচাই হয়নি:** এই phase-এ ফোনের viewport-এ আসল চালিয়ে দেখা।

---

### Phase 15: Tests ও Golden Story (Phase 9 থেকে চলমান)

- **Fixtures (v2.3, অগ্রাধিকার অনুযায়ী):** `apps/api/tests/fixtures/golden/` এ পাঁচটি গল্প:
  - **G1 কথোপকথন:** ছাত্র ও শিক্ষকের (৩ জন বক্তা পর্যন্ত) মৌলিক সংলাপ, Script mode-এ; লাইব্রেরি/পড়ার ঘর/ক্যাম্পাস। আমি লিখে দেব।
  - **G2 ইতিহাস/ইসলামিক:** যেমন বাইতুল হিকমাহ ও আল-খাওয়ারিজমি নিয়ে কথোপকথন (আমি লিখব, **তথ্য আপনি যাচাই করবেন**)। সঙ্গে আলাদা ছোট fixture **G2b**: `sacred` চিহ্নিত চরিত্র, যাতে Depiction guard পরীক্ষা হয়।
  - **G3 `my-life-my-rules`:** আপনার গল্প (আধুনিক শহুরে, মনোলগ + সংলাপ)।
  - **G4** গ্রামীণ লোককাহিনি।
  - **G5** শেষে চমকওয়ালা ছোট গল্প।
- **`python -m tools.eval_story`:** গল্পগুলো পাইপলাইনে চালিয়ে scorecard ছাপে: coverage, repetition, scene সংখ্যা, resolved %, বক্তা-শুদ্ধতা, audio QA।
- **Mock LLM test:** প্রতিটি stage-এর validator ও repair-যুক্তি LLM ছাড়া test; ছোট model-এর ভাঙা output-এর নমুনা ("নিwebtokenমম", পুনরাবৃত্তি) fixture হিসেবে রাখা।
- **Playwright smoke (ফোনের viewport):** project বানানো, analyze, storyboard দেখা।
- **Contact sheet পর্যালোচনা:** প্রতি phase-শেষে storyboard.jpg চোখে দেখা, Appendix D-র তালিকা।
- Phase merge-এর আগে scorecard `Progress.md`-এ।

---

### Phase 16: Style Preset ও Content Pack (Phase 10-14-এর সঙ্গে সমান্তরাল)

**লক্ষ্য:** একই পাইপলাইনে কথোপকথন (প্রথম), ইতিহাস/ইসলামিক, narrated cinematic ও pantomime; প্রতিটির ছন্দ আলাদা, সব মান আপনি বদলাতে পারবেন।

**16.1 Style Preset ব্যবস্থা**
- `presets/*.json`: `id`, নাম, ফরম্যাট বিকল্প (16:9 / 9:16), cut-হারের লক্ষ্য, গড় shot-এর পাল্লা, framing-মিশ্রণ, camera নড়াচড়ার মাত্রা, `music_mode` (`none` / `ambient` / `music`), SFX ঘনত্ব, subtitle ডিফল্ট (সব preset-এ বন্ধ), বক্তা-রং, text-card ব্যবহার, Depiction guard, ডিফল্ট asset-pack।
- Reference-এর মাপ থেকে প্রাথমিক মান (মেপে ঠিক হবে):

| Preset | ধরন | গড় shot | Camera | Music ডিফল্ট |
| --- | --- | --- | --- | --- |
| `dialogue` (**প্রথম**) | সাজিদ-ধরন কথোপকথন | ~6-12 s, framing বদলে | প্রায় স্থির, সামান্য drift | বন্ধ বা খুব হালকা |
| `islamic_history` (**দ্বিতীয়**) | ইতিহাস/ইসলামিক narration + সংলাপ | ~4-8 s | ধীর, সিনেমাটিক wide | `ambient` |
| `narrated_cinematic` | Free Fire/`my life my rules` ধরন | ~3-5 s | ধীর drift + close-up | `music`, নিচু |
| `pantomime_fast` | Inkora-ধরন (কথাহীন) | ~3 s | দ্রুত zoom/cut | `music` + SFX বেশি |

- Preset হলো শুরুর বিন্দু; project-এ প্রতিটি মান বদলানো যায়। Template (Phase 8) এই preset-কে ধারণ করে।

**16.2 Dialogue engine (প্রথম অগ্রাধিকার)**
- **ইনপুট:** Script mode ও inline hint (10.2)।
- **Turn-ভিত্তিক timeline:** প্রতিটি turn একজন বক্তা ও একটি voice; বক্তা বদলালে shot বদলায়।
- **Shot-প্যাটার্ন:** two-shot (জায়গা চেনানো) → বক্তা A (medium) → শ্রোতা B-র প্রতিক্রিয়া (close-up, ≥1.5 s) → B বলে → A-র প্রতিক্রিয়া... একই framing ~10 s-এর বেশি নয়; দীর্ঘ কথায় cutaway (বই, মানচিত্র, কাগজ, বোর্ড)।
- **মুখ ও নড়াচড়া:** শুধু বক্তার মুখ নড়ে (lip-flap, Phase 7); অন্যরা idle (চোখ পিটপিট, মাথা নাড়া, হাতের ছোট নড়াচড়া)। শ্রোতার প্রতিক্রিয়ার ভঙ্গি (ভ্রু তোলা, মাথা নাড়া, হাসি) `reaction` ট্যাগে।
- **Text card (reference #1-এর চকবোর্ড/কাগজ):** ছবির ভেতরে লেখা (`prop_text`)। **লেখা LLM বানায় না:** আপনার মূল লেখা থেকে `highlight_span` (শুরু-শেষ অক্ষর) বা `[কার্ড: ...]` hint।
- **জায়গার লেবেল** (`location_tag`, ওপরের কোণে) ও channel watermark: ঐচ্ছিক।
- **বক্তা-রং:** subtitle চালু থাকলে বক্তাভেদে রং/নাম (ঐচ্ছিক)।
- **Voice:** প্রতি বক্তার আলাদা voice (12.3)।

**16.3 Islamic/History pack**
- **পবিত্র ব্যক্তিত্বের চিত্রায়ন (Depiction guard; ডিফল্টে চালু, আপনি নিশ্চিত করেছেন):** নবী-রাসূল (আলাইহিমুস সালাম) এবং অনেক আলেমের মতে সাহাবা, আহলে বাইত ও ফেরেশতাদের মুখ আঁকা নিয়ে সতর্কতা আছে। তাই `islamic_history` preset-এ চরিত্রে `sacred` চিহ্ন দিলে মুখ আঁকা হয় না। বিকল্প: (ক) আলো/নূরের আকৃতি, (খ) পেছন বা দূর থেকে silhouette, (গ) frame-এর বাইরে থেকে কণ্ঠ ও প্রতিক্রিয়া-shot, (ঘ) নাম-ক্যালিগ্রাফি কার্ড।
  - নাম-তালিকা মিললে সিস্টেম **প্রস্তাব** দেয় ("এটি পবিত্র ব্যক্তিত্ব হতে পারে, কীভাবে দেখাবেন?"); চুপচাপ কিছু ঠিক করে না, আবার মুখ এঁকেও ফেলে না।
  - কোন ব্যক্তিত্বের জন্য কী, সে সিদ্ধান্ত আপনার (আপনার বোঝাপড়া ও আলেমের মত অনুযায়ী)। আমি ফিকহি রায় দিচ্ছি না, শুধু ভুল করে মুখ আঁকা ঠেকানোর ব্যবস্থা রাখছি।
- **ধর্মগ্রন্থের লেখা:** কুরআনের আয়াত, হাদিস, দু'আ কখনো LLM দিয়ে লেখা, বদলানো বা "ঠিক করা" হবে না (D1-এর কড়া রূপ)। আপনি যাচাইকৃত উৎস থেকে পেস্ট করবেন; সঙ্গে `উৎস` ক্ষেত্র (সূরা:আয়াত বা হাদিস-গ্রন্থ ও নম্বর), যা storyboard-এ ও ভিডিওর description-এর খসড়ায় আসবে। কোনো উন্মুক্ত কুরআন-টেক্সট ডেটাসেট ব্যবহার করলে তার license নিজে যাচাই করুন।
- **আরবি লেখা:** আরবি ফন্ট (যেমন Amiri বা Noto Naskh Arabic, দুটোই OFL; license যাচাই), ডান-থেকে-বামে ঠিক shaping, হারাকাত/তাশকিলসহ: Remotion spike (9.8) ও Phase 13-এ test।
- **তিলাওয়াত/নাশিদ:** কারো রেকর্ড করা তিলাওয়াত বা নাশিদ কপিরাইটযুক্ত। ব্যবহার করতে হলে CC0 বা লিখিত অনুমতির প্রমাণ (12.6-এর নিয়ম); না থাকলে narrator-এর পাঠ, নীরবতা বা ambient।
- **Music নীতি (ডিফল্ট আপনি নিশ্চিত করেছেন):** `music_mode = ambient` ডিফল্ট (বাতাস, পায়ের শব্দ, বাজারের গুঞ্জন, পাখি), কারণ অনেক ইসলামি কনটেন্ট-নির্মাতা বাদ্যযন্ত্র এড়ান এবং এ নিয়ে মতভেদ আছে। বিকল্প `none` / `music`; আপনি বদলাতে পারবেন।
- **ইতিহাসের সঠিকতা:**
  - LLM কোনো তথ্য যোগ করে না (D1): তথ্যের দায় আপনার লেখার।
  - Story Card-এ `era` ও `region` ট্যাগ (যেমন `arabia_7th_century`, `abbasid_baghdad`, `ottoman`, `mughal_bengal`)। Resolver যুগের সঙ্গে বেমানান asset-কে (যেমন আধুনিক ফোন, বিদ্যুতের বাতি) কম নম্বর দেয় এবং **anachronism warning** তোলে।
  - `উৎস-নোট` ক্ষেত্র; মানচিত্র ও টাইমলাইন overlay (নাম ও সাল শুধু আপনার দেওয়া)।
- **Asset pack (শব্দভান্ডারে `pack: islamic_history`):**
  - জায়গা: মসজিদ (বাইরে/ভেতরে: মিহরাব, মিম্বার, কার্পেট), মাদ্রাসা/পাঠশালা, মরুভূমি ও বালিয়াড়ি (দিন/রাত), তাঁবু, উট ও কাফেলা, খেজুর গাছ, সুক/বাজার, পুরোনো শহর (গম্বুজ, মিনার), গ্রন্থাগার/পাণ্ডুলিপি, বন্দর ও জাহাজ, কেল্লা, বাংলার গ্রামের মসজিদ ও ঈদগাহ।
  - পোশাক: জুব্বা/থোব, পাগড়ি (আমামা), কেফিয়া, টুপি, হিজাব, পাঞ্জাবি।
  - জিনিস: রেহাল/বইয়ের স্ট্যান্ড, তসবিহ, ল্যান্টার্ন, কলম-দোয়াত, স্ক্রল, মানচিত্র, তলোয়ার ও ঢাল।
  - পবিত্র স্থাপনার (যেমন কাবা) চিত্রায়ন কীভাবে হবে, তা আপনার নীতি অনুযায়ী আলাদা সিদ্ধান্ত; সেক্ষেত্রে আমি জিজ্ঞেস করব।

**16.4 একই master থেকে 16:9 ও 9:16**
- Background আঁকা হবে 16:9 master হিসেবে; 9:16 পাওয়া যাবে ভার্টিকাল "virtual camera" দিয়ে কেটে (বক্তার ওপর কেন্দ্র করে, ধীর pan)। কথোপকথনে এটি স্বাভাবিক shot/reverse-shot-এর মতো কাজ করে।
- কাজ করবে কি না 9.8-এর spike-এ (Remotion) পরীক্ষা: দুই চরিত্র পাশাপাশি থাকলে ভার্টিকাল কাটে একজন করে দেখা যায়; তাই চরিত্রের অবস্থান (position) scene graph-এ ভার্টিকাল-কাটের কথা মাথায় রেখে।
- ফলে R10 (সত্যিকারের 9:16, letterbox নয়) এবং লম্বা 16:9 ভিডিও দুটোই এক asset-কিটে।

**16.5 পরে:** `narrated_cinematic` ও `pantomime_fast`-এর বিশেষ কাজ (দ্রুত zoom, কথাহীন গল্পের প্রতীক-bubble); আগে প্রথম দুই preset।

**গ্রহণ-মানদণ্ড:**
- **G1 (কথোপকথন):** বক্তা 100% ঠিক; শুধু বক্তার মুখ নড়ে; একই framing ~10 s-এর বেশি নয়; অন্তত একটি প্রতিক্রিয়া-shot প্রতি ৩ turn-এ; 16:9 ও 9:16 দুটোই render হয়।
- **G2 (ইতিহাস/ইসলামিক):** আয়াত/হাদিসের লেখা হুবহু (coverage 100%); আরবি লেখা ঠিক আঁকা; `era` মেলা ≥90%; anachronism warning তোলে (ইচ্ছাকৃত ভুল asset দিয়ে পরীক্ষা)।
- **G2b (Depiction guard):** `sacred` চিহ্নিত চরিত্রের মুখ কোনো frame-এ আঁকা হয় না; নাম-তালিকা মিললে প্রস্তাব আসে, চুপচাপ কিছু হয় না।
- সব preset-এ Subtitle ডিফল্ট বন্ধ ও SRT ডাউনলোডযোগ্য।

---

## 6. Golden Story: `my life my rules` (পরীক্ষার মাপকাঠি)

**v2.3 নোট:** আপনার অগ্রাধিকার (কথোপকথন, ইতিহাস/ইসলামিক) অনুযায়ী Golden তালিকা এখন পাঁচটি (Phase 15 দেখুন)। এই অংশের টেবিল **G3 (`my life my rules`)**-এর; G1, G2, G2b-এর scorecard Phase 16-এর গ্রহণ-মানদণ্ডে।

**Golden Story কী:** আপনার দেওয়া `my life my rules` গল্পটিই, পরীক্ষার স্থির নমুনা (fixture) হিসেবে। প্রতিটি phase-এর পর এই একই গল্প পাইপলাইনে চালিয়ে scorecard মেলানো হয়, যাতে বোঝা যায় মান সত্যিই বাড়ল কি না এবং আগের কাজ ভাঙল কি না। এটি আলাদা কোনো কাজ নয়, আপনাকে নতুন কিছু দিতে হবে না। নিচের table screenshot-এ দেখা অংশ থেকে লেখা **খসড়া**; গল্পের শেষ অংশ screenshot-এ কাটা ছিল, পুরো লেখা কখনো পেলে সেটি যোগ হবে, না পেলেও চলবে। দৃশ্যমান অংশেই প্রায় ২৮টি অনুচ্ছেদ আছে, তাই স্বাভাবিক গতিতে পড়লে ৬০ সেকেন্ডের বেশি লাগার সম্ভাবনা বেশি (প্রথম আসল audio থেকে মেপে নিশ্চিত হবে)।

| # | গল্পের অংশ (সংক্ষেপ) | জায়গা ও মূল জিনিস | চরিত্র, ভঙ্গি, emotion |
| --- | --- | --- | --- |
| 1 | রাত ২টা, শহর নীরব, মাথায় হাজারো চিন্তা | রাতের শহর (wide): দূরের বিল্ডিং, জ্বলা জানালা, চাঁদ; তারপর শোবার ঘর, দেয়ালঘড়িতে ২:০০ | রাফি ঘরে, pensive/tired |
| 2 | জানালার পাশে বসে আকাশে তাকিয়ে "জীবনে কী চাই?" | শোবার ঘর (রাত), জানালা, আকাশ ও চাঁদ; close-up | রাফি `sit_window`, pensive; thought bubble "?" |
| 3 | "মানুষ কী বলবে? সমাজ কী ভাববে? পরিবার? অন্যরা?" | Metaphor: ভিড়ের silhouette + একের পর এক speech bubble (৪ প্রশ্ন) | ছোট রাফি (শিশু-রূপ) ঘেরা, worried |
| 4 | সবাই গড়তে চেয়েছে, কেউ জানতে চায়নি | Metaphor: চারদিক থেকে টানা হাত/puppet-এর সুতো | রাফি মাঝখানে, sad |
| 5 | স্কুল, বিশ্ববিদ্যালয়, চাকরি, বিয়ে, সংসার: একটাই ছক | Montage ৪টি shot: ক্লাসরুম, ক্যাম্পাস, অফিস, সংসার; একই পথে সারি | রাফি/silhouette, tense |
| 6 | অন্যের গল্পে অভিনয় করছে, নিজের গল্প লেখা হচ্ছে না | Metaphor: মঞ্চ, মুখোশ; তারপর ফাঁকা খাতা | রাফি মুখোশ হাতে, তারপর খাতার সামনে, pensive |
| 7 | বন্ধু: "তুই এত চিন্তা করিস কেন?" | চায়ের দোকান/ছাদ (সন্ধ্যা), চায়ের কাপ, বেঞ্চ | বন্ধু (আলাদা কণ্ঠ), রাফি শুনছে, calm |
| 8 | রাফি: "সবাই একই পথে হাঁটলে নতুন রাস্তা কে বানাবে?" | একই জায়গা, রাফির close-up; (ঐচ্ছিক) দুই-ভাগ রাস্তা | রাফি হাসিমুখে, hopeful/determined |
| 9 | বন্ধু: "কিন্তু সিদ্ধান্ত ভুল হলে?" | একই জায়গা, বন্ধুর close-up | বন্ধু, worried |
| 10 | রাফি চুপ থেকে: "ভুল হলে শিখব, পড়ে গেলে উঠব..." | একই জায়গা, বিরতির পর রাফির close-up | রাফি, determined |
| 11 | সেদিন থেকে নিয়ম নিজেই বানানো; "My Life, My Rules"-এর মানে দায়িত্ব | সকাল, শোবার ঘর, টেবিলে খাতা; শিরোনাম কার্ড "My Life, My Rules" | রাফি লিখছে (`write`), hopeful |
| 12 | স্বপ্নের জন্য পরিশ্রম; অপ্রয়োজনীয় সম্পর্ক থেকে দূরে | Montage: টেবিল, laptop, বই, ঘড়ি (সময় যাচ্ছে) | রাফি `type`/পড়া, determined |
| 13 | অনেকে হাসাহাসি করল: অহংকারী, বাস্তবতা বোঝে না, ব্যর্থ হবে | রাস্তা/দোকানের সামনে ভিড়, আঙুল তোলা, speech bubble, হাসির SFX | ভিড় (extras), রাফি দূরে, tense |
| 14 | "কিন্তু রাফি কারও সঙ্গে তর্ক করল না।" | শান্ত রাস্তা/পার্ক, ভোর | রাফি হাঁটছে (side walk), calm |

**Golden scorecard (প্রতি phase-শেষে চালিয়ে দেখানো):**

| মাপ | লক্ষ্য |
| --- | --- |
| Coverage (গল্পের কত % narration/dialogue-এ আছে) | 100% |
| পুনরাবৃত্ত বাক্য | 0 |
| ভাঙা (ল্যাটিন-মেশানো) বাংলা শব্দ | 0 |
| Scene/beat-গুচ্ছ (দৃশ্যমান অংশে) | ≥ 14 |
| সংলাপের বক্তা সঠিক | 100% |
| জায়গা ও মূল জিনিস টেবিলের সঙ্গে মেলে | ≥ 90% |
| Silent fallback (চুপচাপ ডিফল্ট) | 0 |
| `unresolved` লাল scene (Approve-এর আগে) | 0 |
| Audio QA পাস | 100% লাইন |
| Subtitle চালু করলে ছবিতে আঁকা (burned); ডিফল্টে বন্ধ | হ্যাঁ |
| ভিডিও: 1080x1920, 30 fps, -14 LUFS ±1, true peak ≤ -1 dBTP | হ্যাঁ |
| চলমান frame (ffmpeg `signalstats` দিয়ে মাপা) | ≥ 90% |
| Appendix D স্কোর | ≥ 8/10 |

---

## 7. Roadmap ও Milestone

আকার (S/M/L) আপেক্ষিক, দিনের হিসাব নয়। ফোন থেকে কাজ চলছে বলে প্রতিটি milestone-এর শেষে আপনি নিজে চালিয়ে দেখতে পারেন এমন ডেমো ঠিক করা আছে।

| Milestone | Phase | আকার | আপনি যা দেখবেন |
| --- | --- | --- | --- |
| **M1 স্থির ভিত্তি** | 9 | L | Analyze চাপলে অগ্রগতি দেখা যায়, 504 নেই; System check সবুজ; বাংলা subtitle ছবিতে; CI সবুজ; **Remotion spike ও Local TTS bake-off-এর ফল-রিপোর্ট** (এ দুটোর ফল দেখে Phase 11-13 চূড়ান্ত হবে) |
| **M2 ঠিক গল্প** | 10, 16.2 (ইনপুট) | L | G3 থেকে ≥14 scene, হুবহু narration, ঠিক বক্তা, বন্ধু চরিত্র; **G1 কথোপকথন Script mode ও `[জায়গা: ...]` hint পার্স হয়**; ভাঙা লেখা নেই (ভিডিও ছাড়াই storyboard-এ দেখা যাবে) |
| **M3 ঠিক ছবি ও কণ্ঠ** | 11, 12 | XL | প্রতি scene-এ ঠিক জায়গা/জিনিস/ভঙ্গি, লাল-হলুদ-সবুজ coverage (**আগে কথোপকথনের জায়গা**); verified voice; আলাদা চরিত্র-কণ্ঠ; ঐচ্ছিক music/SFX |
| **M4 ভিডিও** | 13, 14, 16.2, 16.4 | L | **G1 কথোপকথনের ভিডিও (16:9 ও 9:16)** ও G3-এর 9:16 ভিডিও, Appendix D ≥8/10; scene যোগ/মোছা/ক্রম বদল |
| **M5 Islamic/History pack** | 16.3 | L | G2 ও G2b পাস: আয়াতের লেখা হুবহু, আরবি ঠিক আঁকা, Depiction guard, anachronism warning, ঐতিহাসিক asset-pack |
| চলমান | 15 | সারাক্ষণ | Scorecard, test, CI |

**Phase 11 ভেতরের ক্রম** (আগে ভুল ধরা, তারপর সুন্দর করা):
1. 11.1-11.4: Scene Graph, শব্দভান্ডার, Resolver, Coverage Report (ভুল দেখা যায়)।
2. (v2.3: কথোপকথনের জায়গা আগে, 11.5-এর অগ্রাধিকার দেখুন।) Golden Story-র জন্য ন্যূনতম asset: শোবার ঘর + জানালা, চায়ের দোকান, ভিড়-silhouette, ডেস্ক, ঘড়ি, ফোন, বই, laptop, speech/thought bubble; pose: বসা, জানালার পাশে বসা, থুতনিতে হাত, লেখা।
3. বাকি asset ও pose, Character Studio, shot planner।
4. Tier 2 AI background (ঐচ্ছিক)।

**কাজের পদ্ধতি:** ছোট ছোট PR; প্রতিটিতে test; প্রতি PR-এ `Progress.md` হালনাগাদ (কী চালানো হয়েছে, কী হয়নি: আগের ধারার সততা বজায় রেখে); প্রতি milestone-এ Golden scorecard।

### v2.0-এর "Done" সংজ্ঞা

- Golden Story থেকে পুরো গল্প অনুযায়ী 9:16 ভিডিও তৈরি, Appendix D ≥ 8/10।
- Golden scorecard-এর সব লক্ষ্য পূরণ।
- কমপক্ষে একটি `verified` বাংলা voice; subtitle ছবিতে আঁকা।
- CI সবুজ, কোনো test dependency-র অভাবে skip নয়।
- GitHub render-এর আসল সময় ও minutes ব্যবহার নথিভুক্ত।
- সব বাইরের asset-এর license `assets/LICENSES.md`-এ।

---

## 8. ঝুঁকি ও আপনার সিদ্ধান্ত

### 8.1 ঝুঁকি

| ঝুঁকি | প্রভাব | প্রশমন |
| --- | --- | --- |
| ছোট CPU/Codespaces-এ ভালো বাংলা LLM চালানো কঠিন | গল্পের মান | কোড-নির্ভর কাঠামো, ছোট ছোট কাজ, Free provider ঐচ্ছিক |
| Free-tier-এর সীমা ও শর্ত বদলায় | কাজ হঠাৎ বন্ধ | Adapter + local fallback; ব্যবহারের আগে শর্ত নিজে যাচাই |
| Codespaces-এ GPU নেই | Local image generation অসম্ভব | Tier 1 মূল; Tier 2 cloud ঐচ্ছিক |
| কোডে আঁকা asset সরল দেখাবে | "পেশাদার" মান নয় | ধাপে ধাপে উন্নতি, নিজের ছবি আপলোড, নিয়মিত আপনার চোখে review |
| বাংলা TTS-এর মান | শ্রোতার অভিজ্ঞতা | Voice test, pronunciation dictionary, নির্বাচিত লাইনে ElevenLabs |
| TTS, music, SFX, ফন্টের license | বাণিজ্যিক ঝুঁকি | `LICENSES.md`; manifest ছাড়া ব্যবহার নয় |
| GitHub Actions minutes ও artifact সীমা | খরচ/আটকে যাওয়া | সময় মাপা (13.6); Preview দিয়ে আগে |
| YouTube-এ স্বয়ংক্রিয়, পুনরাবৃত্তিমূলক কনটেন্টের monetization-নীতি | চ্যানেল-ঝুঁকি | নিজের গল্প, নিজের কণ্ঠ, বৈচিত্র্য; বর্তমান নীতি নিজে যাচাই |
| ছোট model-এ বক্তা শনাক্ত ভুল | ভুল কণ্ঠ | আগে কোড-নিয়ম; UI-তে সম্পাদনা |
| Reference বিশ্লেষণ মাপা ও frame-দেখা, কিন্তু শোনা হয়নি | audio-গঠন ভুল বোঝা | অংশ 3.5-এর উত্তর |
| Remotion-এ asset ও renderer নতুন করে লিখতে হবে; GitHub runner-এ ধীর বা memory-ঘাটতি হতে পারে | সময় ও জটিলতা | 9.8 spike আগে; পাশাপাশি দুই renderer; FFmpeg fallback |
| Remotion license (এখন ব্যক্তি/≤3 জনের জন্য বিনামূল্যে; 5.0-এ সামান্য বদল আসবে) | ভবিষ্যতে খরচ | আপগ্রেডের আগে শর্ত পড়া; দল বড় হলে Company License |
| Groq-এর Free-tier সীমা ও model তালিকা বদলাতে পারে; গল্প বাইরে যায় | কাজ থেমে যাওয়া / গোপনীয়তা | কনফিগারযোগ্য model, cache, backoff, local fallback |
| Local বাংলা TTS ধীর বা মান কম হতে পারে; একাধিক কণ্ঠ কঠিন | ভয়েসের মান | 9.9 bake-off; ভারী model Actions-এ; কণ্ঠ-বৈচিত্র্যের বিকল্প |
| CC0 music/SFX-এর পছন্দ সীমিত, সবই CC0 কি না ভুল হতে পারে | license ঝুঁকি | প্রতি track-এর license-পাতা `sources.json`-এ; manifest-এ প্রমাণ না থাকলে ব্যবহার নয় |

### 8.2 সিদ্ধান্ত-লগ (আপনার উত্তর ও প্ল্যানে প্রভাব)

| # | প্রশ্ন | আপনার উত্তর | প্ল্যানে প্রভাব |
| --- | --- | --- | --- |
| 1 | Free-tier cloud LLM ঐচ্ছিক provider? | ঠিক আছে | 10.8: provider adapter |
| 2 | (Groq নিয়ে আপনার মন্তব্য) | Groq প্রায় বিনামূল্যে, ব্যবহার করা গেলে ভালো | Groq প্রথম LLM provider (10.8)। **আমি এটিকে LLM-এর উত্তর ধরেছি।** AI background (Tier 2)-এর ক্ষেত্রে: Groq ছবি বানায় না, তাই ওটা এখনও অনির্ধারিত, ডিফল্ট বন্ধ |
| 3 | ভিডিওর দৈর্ঘ্য | ঠিক আছে | স্বাভাবিক দৈর্ঘ্য (60-180 s); condense বন্ধ (10.5, 10.9) |
| 4 | Art style | ঠিক আছে | Flat vector রাখা |
| 5 | Reference ভিডিও | ঠিক আছে, mp4 পাঠিয়েছেন | অংশ 3 ও Appendix D মেপে ভরা হয়েছে (v2.2); নতুন কাজ R1-R12 |
| 6 | ElevenLabs | তেমন নয়, মূল হলো local | Local-first (D11); 9.9 ও 12.2 bake-off; ElevenLabs ডিফল্ট বন্ধ |
| 7 | Golden Story-র সম্পূর্ণ লেখা | "ওটা তো টেস্টের জন্য দিয়েছিলাম" | **ঠিক বুঝেছেন, ওটা টেস্টের গল্পই।** Golden Story মানে ওই টেস্ট গল্পটাই, প্রতিটি পরিবর্তনের পর চালিয়ে দেখা যে মান বাড়ল না কমল। পুরো লেখা পাঠানো বাধ্যতামূলক নয়; screenshot-এর দৃশ্যমান অংশই যথেষ্ট। অন্য তিনটি test গল্প আমি লিখে দেব |
| 8 | Music | CC0 track | 12.6: শুধু CC0, `sources.json` + `fetch_assets.py` |
| + | Remotion | ভালো হলে সেটাই | 9.8 spike, 13.0 migration (শর্তসাপেক্ষ), D9 |
| 9 | কোন ধরন (v2.2) | সব ধরন, অপশন সহ; প্রথম কথোপকথন (সাজিদ) ও ইতিহাস/ইসলামিক | Phase 16, D12; Dialogue engine আগে |
| 10 | কণ্ঠ ও শব্দ (v2.2) | Narration; প্রয়োজনে music ও SFX | `music_mode` ও SFX ঐচ্ছিক, preset ভেদে ডিফল্ট |
| 11 | Subtitle (v2.2) | ডিফল্ট চালু নয়, চাইলে চালু | 12.8, R12: ডিফল্ট বন্ধ, SRT সবসময় |
| 12 | Islamic preset-এর music (v2.3) | ডিফল্ট (সুপারিশ মেনে) | `music_mode = ambient` ডিফল্ট; none/music বদলানো যায় (16.1, 16.3) |
| 13 | Depiction guard (v2.3) | ডিফল্ট (সুপারিশ মেনে) | `islamic_history` preset-এ ডিফল্টে চালু; `sacred` চিহ্নে মুখ আঁকা হয় না (16.3) |

**এখনও বাকি (আপনার দিক থেকে):**
- G2-এর ইতিহাস-কথোপকথন আমি লেখার পর তথ্য যাচাই।
- Groq account খুলে API key তৈরি (Codespaces secret `GROQ_API_KEY`); limits পাতায় সংখ্যাগুলো দেখে নেওয়া।
- Bake-off-এর পর voice শুনে নম্বর দেওয়া।

---

## Appendix A: Scene Graph v1 (উদাহরণ: Golden Story, scene 2)

```json
{
  "uid": "sc_02",
  "order": 2,
  "text": {
    "narration": "জানালার পাশে বসে সে আকাশের দিকে তাকিয়ে ভাবছিল, জীবনে সে আসলে কী চায়?",
    "dialogue": []
  },
  "setting": {
    "location": "bedroom_window",
    "time_of_day": "night",
    "weather": "clear",
    "indoor": true,
    "backdrop_extra": ["city_lights_far", "moon"]
  },
  "shots": [
    { "type": "close_up", "camera": "slow_zoom_in", "duration_hint": 4.0 }
  ],
  "characters": [
    {
      "id": "rafi",
      "variant": "adult",
      "pose": "sit_window",
      "expression": "pensive",
      "facing": "three_quarter_left",
      "position": "center_right",
      "wardrobe": "night_tshirt"
    }
  ],
  "props": [
    { "id": "window_frame", "slot": "left" },
    { "id": "bed", "slot": "back" },
    { "id": "wall_clock", "slot": "top_left", "state": "2am" }
  ],
  "overlays": [
    { "type": "thought_bubble", "icon": "question_mark", "at": "on_text:কী চায়" }
  ],
  "sfx": ["night_ambience", "distant_traffic"],
  "music_mood": "reflective",
  "emotion": "pensive",
  "metaphor": null,
  "confidence": { "location": 0.9, "props": 0.8, "pose": 0.85 },
  "flags": []
}
```

নোট: `pensive`, `tired`, `worried`, `proud` বর্তমান Emotion enum-এ নেই; 11.5-এ যোগ হবে। `text`-এর বাংলা লেখা সবসময় 10.1-এর `source_range` থেকে কপি, LLM-এর আউটপুট নয়।

## Appendix B: Scene Director prompt-এর খসড়া (ইংরেজি)

```text
SYSTEM
You are a visual director for a 2D animated short. You annotate scenes; you never write story text.
Rules:
- The story text is Bengali. Never rewrite, translate, summarize, or output Bengali.
- Reply with one JSON object only, in English, matching the schema.
- Every id must come from the ALLOWED lists. If nothing fits, use "unknown" and say what you need in "note" (max 12 words).
- Use only characters from the Story Card.
- shot: wide for a new place, medium for action, close_up for strong emotion or dialogue.
- Do not repeat yourself. Keep every list under 6 items.

ALLOWED
locations: [... from assets/vocab/locations.json ...]
props: [...]   poses: [...]   expressions: [...]
metaphors: [...]   sfx: [...]   camera: [...]

INPUT
story_card: { setting, tone, characters }
previous_scene_summary: "..."
beats: [ { uid, kind, speaker, text } ]   // 3 to 5 beats

OUTPUT: Scene Graph tag fields only (setting, shots, characters, props, overlays, sfx, music_mood, emotion, metaphor)
```

পরামর্শ: JSON schema (`format`) Ollama-তে পাঠানো (আছে), তবে এবার schema ছোট; Allowed তালিকা `enum` আকারে schema-তেও ঢোকানো যাবে।

## Appendix C: শব্দভান্ডারের বীজ (`assets/vocab/`)

**locations:** `bedroom_window`, `bedroom_desk`, `living_room`, `kitchen`, `classroom`, `school_ground`, `university_campus`, `office`, `tea_stall`, `street_day`, `street_night`, `rooftop`, `park`, `bus_stop`, `bazaar`, `village_yard` (উঠান), `paddy_field`, `river_ghat`, `mosque_front`, `hospital`, `library`, `cafe`, `city_skyline_night`, `forest`, `village`, `river`, `field`, `road`, `sea`, `mountain`

**props (গুচ্ছ):**
- ঘর: `window_frame`, `bed`, `desk`, `chair`, `curtain`, `lamp`, `wall_clock`, `mirror`, `bookshelf`
- কাজ/পড়া: `laptop`, `book`, `notebook`, `pen`, `certificate`, `backpack`
- রোজকার: `phone`, `tea_cup`, `bench`, `suitcase`
- রাস্তা: `bus`, `rickshaw`, `cng`, `lamp_post`, `signboard`
- প্রকৃতি: `tree`, `flowers`, `rock`, `moon`, `sun`, `clouds`
- আগের: `hut`, `lantern`, `boat`, `fence`, `table`, `campfire`

**metaphors:** `crowd_silhouettes_speech`, `split_road`, `queue_same_path`, `puppet_strings`, `mask_and_stage`, `blank_notebook`, `clock_ticking`, `chains`, `staircase`, `sunrise`, `mirror_self`, `pulling_hands`

**sfx:** `night_ambience`, `distant_traffic`, `clock_tick`, `door`, `footsteps`, `phone_buzz`, `keyboard`, `crowd_murmur`, `crowd_laugh`, `wind`, `rain`, `whoosh`

প্রতি এন্ট্রিতে বাংলা synonym থাকবে (যেমন `tea_stall`: চায়ের দোকান, চা-স্টল, টং দোকান; `rooftop`: ছাদ, ছাদের উপর)।

## Appendix D: Reference বিশ্লেষণ-ছক ও ভিডিও চেকলিস্ট

### D.1 Reference-এর মাপ (v2.2-এ ভরা)

| মাপ | #1 সাজিদ | #2 Inkora | #3 Free Fire |
| --- | --- | --- | --- |
| মোট দৈর্ঘ্য | 173 s | 72 s | 178 s |
| Cut সংখ্যা | ~12-25 | ~22 | ~39 |
| গড় shot | ~11-14 s | ~3.2 s | ~4.5 s |
| আলাদা জায়গা (নমুনা frame) | ~8 | ~7 | ~8 |
| চরিত্র সংখ্যা (নমুনা frame) | ~3-4 | ~6 | ~6 + ভিড় |
| Camera | বেশিরভাগ স্থির | zoom/close-up, নড়াচড়া | wide থেকে close-up, ধীর drift |
| Caption/লেখা | জায়গার লেবেল, watermark, ছবির ভেতরের লেখা | নমুনায় নেই | নমুনায় নেই |
| কণ্ঠ (narrator বনাম চরিত্র) | শোনা হয়নি | শোনা হয়নি | শোনা হয়নি |
| Music/SFX | শোনা হয়নি | টানা শব্দ, -14 LUFS | টানা শব্দ, -8.8 LUFS (অতি উচ্চ) |
| চরিত্রের নড়াচড়া | কম (67% চলমান) | বেশি (95%) | সবসময় (99%) |
| Hook ও শেষ কীভাবে | মাপা যায় না, শুনে/দেখে বলতে হবে | তাই | তাই |

### D.2 Golden ভিডিওর ১০-পয়েন্ট চেকলিস্ট (প্রতিটি হ্যাঁ/না; লক্ষ্য ≥ 8)

1. প্রথম ৩ সেকেন্ডে hook আছে (প্রশ্ন বা শক্তিশালী দৃশ্য)।
2. গল্পমূলক shot গড় 3-4.5 সেকেন্ড (কথোপকথনে সর্বোচ্চ ~10 সেকেন্ড, framing বদলিয়ে)।
3. প্রতি scene-এ জায়গা গল্পের সঙ্গে মেলে।
4. চরিত্র সব scene-এ একই চেহারায়।
5. কমপক্ষে ৫টি আলাদা pose ব্যবহৃত।
6. কথার সময় মুখ নড়ে; narrator ও চরিত্রের কণ্ঠ আলাদা।
7. Subtitle ছবিতে, বাংলা ঠিক, safe zone মানা।
8. Narration পরিষ্কার; music নিচে নামে; SFX আছে; loudness -14 LUFS ±1, true peak ≤ -1 dBTP।
9. শেষ স্পষ্ট (বার্তা বা চমক)।
10. কোনো ভাঙা শব্দ বা বার বার বাক্য নেই; ≥ 90% frame চলমান (স্থির slideshow নয়)।

---

*এই plan `Progress.md`-এর সঙ্গে রাখুন। Phase শেষে সেখানে "কী চালানো হয়েছে / কী হয়নি / Golden scorecard" আগের মতোই সৎভাবে লিখতে হবে।*
