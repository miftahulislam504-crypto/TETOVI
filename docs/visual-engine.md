# Visual Engine (Phase 4)

Storyboard থেকে প্রতিটি Scene-এর 2D frame তৈরি করে: background, prop, character, আলো, camera move ও transition।
Code: `apps/api/app/visual_engine/` (engine), `apps/api/app/routers/visual.py` (API), UI: project page-এর "Visuals" অংশ।

কোনো image model বা external API লাগে না। সব asset code দিয়ে আঁকা SVG, তাই offline চলে। নমুনা: `docs/images/visual-library.jpg`।

## Pipeline

```text
Storyboard + Character Bible + user-র পছন্দ (overrides)
  -> composer   background, prop, character-এর জায়গা, expression, আলো  =>  composition (JSON)
  -> motion     camera keyframe, parallax, idle, transition             =>  motion plan (JSON)
  -> svg        composition + motion  =>  একটি self-contained SVG (still বা animated preview)
  -> raster     SVG  =>  PNG  (FFmpeg-এর librsvg; ঐচ্ছিক)
```

Composition প্রতিবার Storyboard থেকে নতুন করে তৈরি হয়, তাই পুরোনো হতে পারে না। "Outdated" শনাক্ত হয় hash মিলিয়ে
(composition + motion + uploaded image-এর hash); voice engine যেভাবে audio-র জন্য করে।

## Asset library

| ধরন | তালিকা | বাছাই |
| --- | --- | --- |
| Background (10) | field, village, forest, river, sea, mountain, city_street, interior_room, desert, road | Scene-এর `location` আগে, না মিললে `visual_description`; কিছু না মিললে field |
| Prop (10) | tree, hut, lantern, lamp_post, boat, rock, fence, table, campfire, flowers | Scene-এর লেখায় উল্লেখ থাকলে, পড়ার ক্রমে, সর্বোচ্চ 3টি; boat জলে ভাসে |
| Weather | none, rain, fog | লেখায় rain/storm/fog থাকলে |
| Character | Character Bible থেকে আঁকা figure | নিচে |

আলো আসে `time_of_day` থেকে (dawn, morning, afternoon, evening, night): আকাশ, সূর্য বা চাঁদ, তারা, প্রতিটি রঙের tone।
`emotion` থেকে আসে হালকা রঙের পোঁচ ও vignette। Background-এর আকার শুধু background id-র ওপর নির্ভর করে, তাই একই জায়গা
সব scene-এ একই দেখায়; বদলায় শুধু আলো ও framing।

Keyword তালিকা `visual_engine/library.py`-এ, বাংলা শব্দসহ। বাংলা শব্দ শব্দের শুরুতে মিললেই ধরা হয় (যেমন `বন` "জীবন"-এর
ভেতরে ধরা পড়ে না)।

## Character consistency

`CharacterProfile` তৈরি হয় **শুধু Character Bible থেকে**, কোনো scene থেকে নয়। তাই একই character সব scene-এ একই চেহারার।
Scene অনুযায়ী বদলায় শুধু expression, pose ও facing।

Bible-এর লেখা থেকে যা পড়া হয়: বয়স (সংখ্যা বা শব্দ: child, teen, adult, elder), গায়ের রং (fair, olive, dark skin...),
চুলের রং ও ধরন (short, long, braids, bun, curly, bald), দাড়ি-গোঁফ, চশমা, টুপি, পোশাকের ধরন (trousers, shorts, dress,
saree/lungi লম্বা), জামা ও প্যান্টের রং। **এর বাইরের কিছু আঁকা হয় না** (গয়না, দাগ, জুতার রং ইত্যাদি)। কিছু না থাকলে
character id থেকে স্থির (stable) একটি রং বাছা হয়, তাই ফলাফল প্রতিবার একই।

Expression = Emotion enum-এর 10টি নাম (neutral, happy, sad, angry, fearful, surprised, tense, calm, hopeful, determined)।
যে character কথা বলে সে নিজের প্রথম dialogue-এর emotion দেখায়; অন্যরা scene-এর emotion। Pose: stand, walk, raised।

## Layout

Character সংখ্যা অনুযায়ী template: `empty`, `solo`, `duo`, `trio`, `group`। বাঁ থেকে ডানে সাজানো, কেন্দ্রের দুই পাশের জন
একে অপরের দিকে তাকায়। সবার উচ্চতার অনুপাত বয়সের অনুযায়ী (শিশু ছোট)।

Canvas: 16:9 = 1920x1080, 9:16 = 1080x1920, 1:1 = 1080x1080।

**16:9**: কয়েকজন হলে সবাইকে ছোট করা হয় যাতে ঢেকে না যায়; তিনজনের বেশি হলে একজন-পর-একজন সামান্য পেছনে।
Phase 4 থেকে বদলায়নি (70টি scene-এ আগের কোডের সঙ্গে হুবহু মিলিয়ে দেখা হয়েছে)।

**9:16** (Phase 7-এর পালিশ): ছবি সরু, তাই character বড় আঁকা হয় (দুজনে প্রায় 38% উচ্চতা, আগে 31%)।
তিনজন বা বেশি হলে দুই সারিতে দাঁড়ায়: জোড় সংখ্যক জন সামনে, বিজোড়রা পেছনে (14% ছোট, উচ্চতার 4.5% ওপরে)।
এক সারির দুজন কখনো একে অপরের ওপর পড়ে না; ভিন্ন সারির জন কিছুটা ঢাকতে পারে। প্রান্তের জন সবসময় ছবির ভেতরে থাকে।
Prop-এর চওড়া frame-এর 36%-এর বেশি হয় না (আগে কুটির বা নৌকার মতো চওড়া prop ছবির পাশে কেটে যেত) এবং 22%, 78%, 50% জায়গায় বসে।

**9:16 ও 1:1-এ পা উঁচুতে** (9:16 = উচ্চতার 72%, 1:1 = 79%; 16:9 = 88%): burned subtitle (`render_engine/captions.py`)
character-এর নিচে মাটির ওপর পড়ে, পায়ের ওপর নয়। 9:16-এ subtitle নিচ থেকে 15% ওপরে, কারণ ফোনের app নিচের অংশ ঢাকে।

## Motion plan

প্লেন data; preview, still frame ও Phase 5 সবাই একই plan পড়ে:

- `camera`: দুটি keyframe (scene progress 0 ও 1), ease-in-out। `static` হলেও 2% ধীর drift থাকে, যাতে ছবি জমে না যায়।
  `pan_left` মানে camera বাঁয়ে যায়, ছবি ডানে সরে।
- `parallax`: sky 0.15, far 0.35, mid 0.65, ground ও characters 1.0, fore 1.25। Pan-এ কাছের স্তর বেশি সরে।
- `idle`: দাঁড়ানো character-এর ধীর ওঠানামা; emotion অনুযায়ী মাপ ও গতি (fearful দ্রুত, calm ধীর)।
- `transition_in` / `transition_out`: Scene-এর `transition` বোঝায় এই scene কীভাবে **পরেরটিতে** যায়, তাই `transition_in` আসে
  আগের scene থেকে (প্রথম scene-এ cut)। সময় scene-এর 35%-এর বেশি হয় না।

Progress 0..1 ধরা হয়েছে, সেকেন্ড নয়, কারণ আসল scene-দৈর্ঘ্য voice থেকে আসবে (Phase 5)। এখন `estimated_duration_seconds` ধরা।

## Rig: অঙ্গ, চলা ও মুখ (Phase 7, `visual_engine/rig.py`)

Character-এর ছবি এখন joint ধরে আঁকা যায়: দুই হাতের কাঁধ ও কনুই, দুই পায়ের কোমর, মাথার কাত, শরীর ওঠা, চোখের পলক, মুখ।
Rig pose একটি সাধারণ dict (`arm_l`, `arm_r`, `elbow_l`, `elbow_r`, `leg_l`, `leg_r`, `head`, `lift`, `blink`, `mouth`);
`draw_figure(..., rig)` সেই pose-এ আঁকে। **`rig` না দিলে ছবি আগের মতোই হুবহু** (450টি চরিত্র-ভাব-pose-মুখ মিশ্রণে বাইট ধরে মিলিয়ে দেখা হয়েছে)।

- সময় থেকে pose: `joints_at(character, emotion, t, speaking, mouth)` খাঁটি function: কোনো অবস্থা এক frame থেকে অন্য frame-এ যায় না,
  তাই যেকোনো frame আলাদাভাবে, যেকোনো ক্রমে, যেকোনো মেশিনে একই আঁকা হয়।
- Fixed pose এখন animation clip: `stand` = ধীর দুলুনি ও পলক; `walk` = জায়গায় পা-ফেলা (এক পা বাইরে এসে ফেরে) ও শরীর ওঠানামা;
  `raised` = হাত নাড়া।
- Emotion শরীরে: `POSTURE` সারণী (হাত কতটা বাইরে, কনুই কতটা ভাঁজ, মাথার কাত, শক্তি)। Fearful হাত বুকের কাছে ও সামান্য কাঁপে,
  happy সামান্য লাফায়, sad হাত ঝুলে থাকে।
- কথা বলার সময় মাথা নড়ে ও এক হাত অঙ্গভঙ্গি করে, শক্তি emotion অনুযায়ী। প্রথম শব্দের 0.25 s আগে থেকে শুরু ও শেষ শব্দের 0.45 s পরে থামে, ঝটকা নেই।
- মুখের চার আকৃতি: `rest` (ভাবের নিজের মুখ), `small`, `mid`, `wide`।
- Rig শুধু **ভিডিওতে** চলে (`render_engine/frames.py`)। Visual Studio-র still ও CSS preview আগের মতো স্থির pose দেখায়;
  নড়াচড়া ও মুখ দেখতে "preview" মানে ছোট একটি ভিডিও render করুন।
- Character আপলোড করা ছবি হলে rig নেই (ছবি স্থির), শুধু আগের ওঠানামা।

## Phase 11: Scene Graph, Asset Kit, Resolver (আপডেট প্ল্যান v2, 11.1–11.5)

গল্প ও ছবির মাঝে এখন একটিই চুক্তি: **Scene Graph** (`GET /api/projects/{id}/scene-graph`, schema: `schemas/scene_graph.py`)। এটি storyboard থেকে প্রতিবার পড়া হয়, আলাদা করে জমানো নয়, তাই বাসি হতে পারে না।

### পথ

```
scene.direction (Phase 10 ট্যাগ)  ->  resolver.resolve_scene  ->  composer.compose_scene  ->  svg.render_frame
                                          |                            |
                                   registry.py (কোন id-র ছবি আছে)      composition["resolution"] (রিপোর্ট)
```

- `visual_engine/registry.py`: **একমাত্র জায়গা** যেখানে বন্ধ শব্দভান্ডার (`assets/vocab`) আর আঁকা ছবি জোড়া লাগে। প্রতিটি id হয় `exact` (নিজের ছবি), `close` (হাতে বাছা কাছাকাছি ছবি, কারণসহ) অথবা `none`।
- `visual_engine/resolver.py`: প্রতিটি জায়গা, জিনিস, ভঙ্গি, মুখ ও প্রতীকের জন্য `{wanted, id, confidence, status, source, reason, alternatives}`। **ছবি না থাকলে ডিফল্ট বসে না**: জায়গা হয় "ছবি নেই" placeholder (ধূসর, কর্ণাকৃতি দাগ), আর রিপোর্টে লাল।
- `visual_engine/coverage.py`: লাল জিনিসগুলো approve gate-এর সমস্যা হিসেবে (`storyboard-check`, `approve-storyboard`)। "Warning সহ approve" আগের মতোই কাজ করে।

### Confidence ও রং

| confidence | status | রং | মানে |
| --- | --- | --- | --- |
| ≥ 0.85 | `ok` | সবুজ | নিজের ছবি আছে |
| 0.6 – 0.85 | `review` | হলুদ | কাছাকাছি ছবি, বা মডেলের অনুমান, বা সময়ের সঙ্গে খাপ খায় না |
| < 0.6 | `unresolved` | লাল | ছবি নেই; Approve বন্ধ |

হিসাব: ছবির ভিত্তি মান (exact 1.0; close-এর নিজস্ব সংখ্যা) × উৎসের আস্থা (`hint` 1.0, `model` 0.92, `inherited` 0.85, `default` 0.5) × সময়ের শাস্তি (জায়গা 0.7, জিনিস 0.8, আকাশের জিনিস যেমন রাতে সূর্য 0.4)। প্রতীক (metaphor) ঐচ্ছিক, তাই ছবি না থাকলে সর্বোচ্চ হলুদ। মডেলের দেওয়া সংখ্যা নয়, এই সূত্র; সংখ্যাগুলো প্রারম্ভিক মান, আসল গল্পে মেপে ঠিক হবে।

### নতুন ছবি (সব কোডে আঁকা, বাইরের কোনো ফাইল নেই, তাই `LICENSES.md`-এ যোগ লাগেনি)

| কী | আগে | এখন | ফাইল |
| --- | --- | --- | --- |
| জায়গা (vocab 34টি) | 7 exact | **23 exact, 7 close, 4 নেই** (kitchen, hospital, cafe, mosque_front) | `places.py` |
| জিনিস (vocab 40টি) | 10 | **40 (36 আঁকা + 4টি আকাশ আঁকে: চাঁদ, সূর্য, মেঘ, তারা)** | `props_more.py` |
| ভঙ্গি (vocab 17টি) | 3 | **13 exact, 3 close (walk_side, laugh, cry), 1 নেই (turn_back)** | `poses.py`, `characters.py` |
| মুখ (vocab 15টি) | 10 | **15** (pensive, tired, worried, proud, smile যোগ) | `characters.py` |
| প্রতীক (vocab 12টি) | 0 | **4**: crowd_silhouettes_speech, queue_same_path, puppet_strings, blank_notebook | `metaphors.py` |

ছবি: `docs/images/phase11-places.jpg`, `phase11-props.jpg`, `phase11-poses.jpg`, `phase11-golden-table-16x9.jpg` ও `-9x16.jpg`।

### জিনিস বসানো (`composer._place_new_prop`, `registry.PROP_LAYOUT`)

- **floor:** মেঝেতে চরিত্রদের পাশে slot-এ। **wall:** পেছনের দেয়ালে (জানালা, ঘড়ি, চকবোর্ড, পর্দা)। **surface:** ডেস্কে বা টেবিলে (laptop, বই, খাতা, কলম, ফোন, চায়ের কাপ, সার্টিফিকেট)।
- সার্ফেস জিনিস আগে খোঁজে আঁকা `desk`/`table`; না পেলে যে জায়গার ব্যাকগ্রাউন্ডে ডেস্ক আঁকা (`registry.BUILTIN_SURFACE`: study_room, library); তাও না থাকলে সামনের মেঝেতে ছোট করে।
- **লিখছে/টাইপ করছে (`write_type`)** এমন চরিত্রের সামনে ডেস্ক বসে। ডেস্ক না চাওয়া হলে রিপোর্টে `implied` (উৎস) হিসেবে যোগ হয়, চুপচাপ নয়।
- জায়গা নিজেই যা আঁকে (`registry.BUILTIN_PROPS`, যেমন শোবার ঘরে বিছানা-জানালা-বাতি) তা দ্বিতীয়বার আঁকা হয় না; রিপোর্টে `drawn_by: background`।
- দেয়াল-ঘড়ি গল্পের লেখা থেকে সময় পড়ে ("রাত ২টা" থেকে 2:00); না পেলে 10:10।
- এক ছবিতে সর্বোচ্চ ৫টি জিনিস আঁকা হয় (`MAX_PROPS`), বাকিগুলো হলুদ "আঁকা হয়নি" হিসেবে রিপোর্টে। **ব্যবহারকারীর নিজের বাছাই এখনও সর্বোচ্চ ৩** (Phase 4-এর নিয়ম, বদলাইনি)।

### ভঙ্গি

বসা (`sit_chair`, `sit_window`, `write_type`) ও মেঝেতে বসা (`sit_floor`) ভঙ্গিতে কোমর বসার উচ্চতায় নামে, নিচে চেয়ার আঁকা হয়। অন্যগুলো শুধু বাহুর কোণ (`poses.POSE_JOINTS`)। ভিডিওর rig (`rig.py`) একই সংখ্যা থেকে শুরু করে, তাই ছবি, preview আর ভিডিও মেলে। ধরে রাখা হাত (যেমন থুতনিতে) কথা বলার সময় নড়ে না (`HELD_ARMS`)।

### সীমাবদ্ধতা (Phase 11-এর এই অংশে যা নেই)

- বাকি ৪টি জায়গা (রান্নাঘর, হাসপাতাল, ক্যাফে, মসজিদের সামনে) ও ৮টি প্রতীকের ছবি নেই; `turn_back` (পেছন ফেরা) নেই।
- Character Studio (11.6: character sheet, wardrobe slot, নামহীন ভিড়), Shot planner (11.7), Tier 2 AI background (11.8) এই অংশে নেই।
- 9:16 ফ্রেমে চরিত্র মাঝখানে থাকায় পেছনের কিছু জিনিস ঢাকা পড়ে (Phase 16.4-এর virtual camera এর সমাধান)।
- Asset-এর ফরম্যাট Python SVG-ই থাকল, কারণ Remotion spike (9.8)-এর ফল এখনও আসেনি।

## Frame ও পরিবর্তন

- **Still frame**: `frame.svg?progress=0` (শুরু) ও `progress=1` (শেষ)। শুধু SVG attribute ব্যবহার করে, তাই browser ও FFmpeg একই আঁকে।
- **Animated preview**: `frame.svg?animated=true`। CSS keyframe সহ SVG, `<img>`-এ চলে; 4 থেকে 10 সেকেন্ডের loop,
  loop-এর মাঝে সংক্ষিপ্ত fade। এটি শুধু preview; ভিডিওর motion Phase 5 motion plan থেকে আঁকবে।
- **Generate**: `POST .../visual/generate` প্রতি scene-এর `scenes/<id>.svg` (ও সম্ভব হলে `.png`) `storage/frames/<project>/`-এ লেখে।
  শুধু যেগুলো নেই, outdated বা failed সেগুলোই আঁকা হয় (`force` দিলে সব)।
- **Preview সবসময় ঠিক**: `frame.svg` generate না করেও বর্তমান Storyboard দেখায়।

PNG আসে FFmpeg-এর `librsvg` decoder দিয়ে (নতুন কোনো dependency নয়)। FFmpeg-এ সেটি না থাকলে PNG বাদ যায়,
SVG ঠিকই তৈরি হয়; UI জানায়।

## Asset replacement (নিজের ছবি)

প্রতি scene-এ: background (library থেকে বা নিজের ছবি), prop (সর্বোচ্চ 3), weather, character-এর expression/pose/facing,
character-এর ক্রম, এবং character বা background-এর জায়গায় নিজের আপলোড করা ছবি।

- শুধু **PNG, JPEG, WebP**; সর্বোচ্চ 6 MB। ধরন বাছা হয় ফাইলের প্রথম byte দেখে, নাম বা header দেখে নয়।
- **SVG আপলোড নেওয়া হয় না**: SVG-তে script থাকতে পারে, আর frame user-এর browser-এ দেখানো হয়।
- ছবি SVG-র ভেতরে data URI হিসেবে বসে, তাই frame ফাইল একা-সম্পূর্ণ। 6 MB-এর ছবিতে SVG প্রায় 8 MB হয়।
  Phase 5-এর render package-এ ছবি আলাদা ফাইল হিসেবে রাখা ভালো; এখনও করা হয়নি।
- আপলোড করা ছবি মুছলে যে scene সেটি ব্যবহার করত সেটি স্বয়ংক্রিয় চেহারায় ফেরে এবং একটি সতর্কবার্তা দেখায়।
- Frame পরিবেশনের header: `Content-Security-Policy: default-src 'none'`, `X-Content-Type-Options: nosniff`।
  SVG আলাদা tab-এ খুললেও কিছু চালাতে পারে না।

## API

| Method | Path | কাজ |
| --- | --- | --- |
| GET | `/api/projects/{id}/visual` | সব scene-এর অবস্থা, catalog, character-এর চেহারা, আপলোড করা ছবি |
| POST | `/api/projects/{id}/visual/generate` | Frame ফাইল লেখা (`scene_id`, `force` ঐচ্ছিক) |
| PUT | `/api/projects/{id}/visual/scenes/{scene_id}` | একটি scene-এর পছন্দ **পুরো** বদলানো; `{}` মানে সব স্বয়ংক্রিয় |
| GET | `/api/projects/{id}/visual/scenes/{scene_id}/composition` | composition ও motion plan (Phase 5-এর ইনপুট) |
| GET | `/api/projects/{id}/visual/scenes/{scene_id}/frame.svg` | `progress` (0..1), `animated` |
| GET | `/api/projects/{id}/visual/scenes/{scene_id}/frame.png` | generate করা PNG (নেই বা outdated হলে 409) |
| PUT | `/api/projects/{id}/visual/assets?kind=&filename=` | ছবি আপলোড (raw body); `kind` = background বা character |
| GET, DELETE | `/api/projects/{id}/visual/assets/{asset_id}` | ছবি দেখা, মোছা |

Status code: Storyboard নেই 409; project, scene বা ছবি নেই 404; অবৈধ পছন্দ বা ছবি 422।
Visual-এর জন্য Storyboard **approve** করা লাগে না (voice-এর মতো নয়): frame সস্তা ও নির্ধারিত, আর edit করার সময় preview
দেখতে পাওয়াই কাজের।

## Database

`scene_visuals` (পছন্দ, শেষ লেখা frame-এর hash ও পথ, status) ও `visual_assets` (আপলোড করা ছবির তথ্য; byte থাকে disk-এ)।
দুটিই `init_db` পুরোনো database-এও নিজে যোগ করে। Job `generate_visuals` হিসেবে `generation_jobs`-এ।

## সীমাবদ্ধতা

- Character সরল flat-style figure। Rig-এ কনুই আছে, হাঁটু নেই; সামনে থেকে দেখা মূর্তি বলে হাত-পা সামনে-পেছনে দোলে না। Walk জায়গায় পা-ফেলা, character এক জায়গা থেকে অন্য জায়গায় যায় না।
- ছবির গুণ বাস্তব মানুষের চোখে যাচাই হয়নি: আমি frame আঁকিয়ে দেখেছি, কিন্তু সুন্দর বা গল্পের উপযোগী কি না সেটি আপনার বিচার।
- Camera-র motion preview ও video-র motion আলাদা কোডে আঁকা হবে (CSS বনাম Remotion); দুটোই একই motion plan পড়ে, কিন্তু
  Phase 5-এ পাশাপাশি মিলিয়ে দেখতে হবে।
