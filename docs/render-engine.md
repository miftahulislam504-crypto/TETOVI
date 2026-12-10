# Timeline ও Video Rendering (Phase 5)

Voice, visual ও Storyboard থেকে একটি timeline বানায়, তা থেকে render package তৈরি করে এবং package থেকে MP4 আঁকে।
Code: `apps/api/app/timeline_engine/` (timeline), `apps/api/app/render_engine/` (package, renderer, job), `apps/api/app/routers/render.py` (API),
UI: project page-এর "Video" অংশ।

কোনো external API বা model লাগে না। Music ও ambient sound FFmpeg-এর signal generator দিয়ে বানানো, তাই license-মুক্ত ও offline।

## Renderer: Remotion নয়, FFmpeg

Plan-এ Remotion আছে; এই phase-এ তা **ব্যবহার করা হয়নি**। কারণ: Remotion-এর জন্য `npm install` ও headless Chromium লাগে, যা এখানে
চালিয়ে যাচাই করা সম্ভব ছিল না; যাচাই না করা renderer দিয়ে "playable MP4" দেওয়া যেত না। বদলে Phase 4-এর SVG frame সরাসরি FFmpeg-এর
`librsvg` দিয়ে আঁকা হয়েছে (Phase 4 PNG-র জন্য যা আগেই ব্যবহার করছিল)। ফল: Python ও FFmpeg ছাড়া কিছু লাগে না; Phase 6-এর GitHub runner-এ
Node বা Chromium install করতে হবে না।

Render package renderer-নিরপেক্ষ (নিচে), তাই পরে Remotion renderer যোগ করলে timeline, package ও API বদলাতে হবে না।

## Pipeline

```text
Storyboard + voice (ready) + visual composition + settings
  -> timeline_engine   narration-কে ঘড়ি ধরে সব সময় বসায়  =>  timeline (JSON)
  -> render_engine/package   self-contained folder        =>  render package
  -> render_engine/pipeline  package পড়ে MP4 আঁকে          =>  video.mp4 ও আনুষঙ্গিক ফাইল
```

## Timeline (`timeline_engine/timeline.py`)

Voice-over-ই ঘড়ি। নিয়ম:

- Scene-এর দৈর্ঘ্য = তার voice-over (pause সহ), কমপক্ষে 1.5 s। Scene একটির পর একটি। Voice-হীন scene (লেখা normalize হয়ে খালি) নেয় `estimated_duration_seconds`।
- Transition cut-এর **মাঝখানে** বসে: scene-এর `transition` তাকে পরের scene-এ নিয়ে যায়। দৈর্ঘ্য fade 0.6 s, dissolve 0.9 s, slide 0.7 s, তবে ছোট scene-এর এক-তৃতীয়াংশের বেশি নয়। ফলে ছবি বদলের সময় narration চলতে থাকে; কোনো scene-এর কথা কাটা পড়ে না। Scene পর্দায় থাকে `visual_start` থেকে `visual_end` (দুই প্রান্তে transition-এর অর্ধেক বেশি); camera move এই পুরো সময়ে চলে।
- Subtitle voice engine-এর মাপা বাক্য-সময় থেকে (`build_cues`), পরীক্ষা করা হয়েছে voice engine-এর নিজের SRT-র সঙ্গে হুবহু মেলে।
- শেষ কথার পর 1 s ধরে রাখা, তাতে শেষ fade-out; শুরুতে 0.5 s fade-in।
- Music: scene-এর emotion থেকে mood (10টি); পাশাপাশি একই mood-এর scene জুড়ে একটি clip। অথবা `assets/music/`-এর ফাইল।
- Ambient sound: scene-এর background, আবহাওয়া ও সময় থেকে (`timeline_engine/ambience.py`): নদী = জল, সমুদ্র = ঢেউ, বৃষ্টি, বাতাস, শহর, ঘর, রাতে খোলা জায়গায় ঝিঁঝি।
- Timeline-এ `tracks` = `voice`, `subtitles`, `music`, `sfx`; সব সময় সেকেন্ডে, পুরো ভিডিওর শুরু থেকে।
- একই input-এ সবসময় একই timeline; `render_hash` বদলায় timeline, visual, audio, ফন্ট বা আপলোড করা ছবি বদলালে। এ দিয়ে UI জানে শেষ ভিডিও "outdated" কি না।

## Render package

```text
package/
  project.json     title, language, canvas, settings, subtitle font
  timeline.json
  manifest.json    প্রতিটি ফাইলের size ও SHA-256
  scenes/          scene-001.json ...  composition ও motion plan, আর (Phase 7 থেকে) `rig`: সংলাপের lip-sync
  assets/uploads/  user-এর আপলোড করা ছবি
  audio/narration/ প্রতি scene-এর WAV (voice engine যেমন লিখেছে)
  audio/music/     user-এর বাছা music ফাইল (থাকলে)
  subtitles/       captions.srt
  fonts/           subtitle-এর ফন্ট
```

Renderer শুধু package পড়ে; database বা storage নয়। Generated music/ambient sound package-এ থাকে না, timeline তাদের নাম দেয় আর renderer বানায়।
`validate_package` (`render_engine/package.py`) render-এর আগে দেখে: সব ফাইল আছে ও manifest-এর সঙ্গে মেলে, scene-গুলো ফাঁক ছাড়া একটির পর একটি,
narration WAV mono 16-bit 24 kHz এবং নিজের জায়গার চেয়ে লম্বা নয়, আপলোড করা ছবি আছে, subtitle ওভারল্যাপ করে না, আর ফন্ট subtitle-এর **প্রতিটি অক্ষর** আঁকতে পারে।

Package-এর আকারের একমাত্র source: `app/timeline_engine/timeline.py` ও `app/render_engine/package.py`। Frontend type `apps/web/src/types/render.ts` তার প্রতিলিপি।

## Character movement ও lip-sync (Phase 7)

Setting `character_motion`: `full` (ডিফল্ট) বা `basic`। `basic` = Phase 5-এর মতো শুধু ওঠানামা; `full` = অঙ্গ নড়া, পলক ও সংলাপে মুখ নড়া
(rig-এর বিবরণ `visual-engine.md`-এ)।

Lip-sync **package বানানোর সময়** voice WAV থেকে হিসাব হয় (`voice_engine/lipsync.py`), renderer-এ নয়, তাই GitHub runner-এ শুধু অক্ষরগুলো পড়ে:
প্রতি 1/25 s-এ একটি অক্ষর: `x` বন্ধ, `s` সামান্য খোলা, `m` মাঝারি, `w` পুরো খোলা। Scene file-এ `rig: {enabled, lipsync: [{segment_id, speaker_id, start, end, fps, frames}]}`।

- শুধু সংলাপ: narration-এর মুখ নেই। ছবিতে নেই এমন character-এর (পর্দার বাইরের কণ্ঠ) entry বাদ যায়।
- **এটি শব্দ নয়, জোর (loudness) মেনে চলে।** Segment-এর নিজের জোরালো মাত্রা ধরে তুলনা করা হয়, তাই আস্তে বলা voice-ও মুখ নাড়ায়। কোন ধ্বনি বলা হচ্ছে তা জানে না: "ও" বা "ই" আকৃতি নেই; লম্বা স্বর আর চিৎকার একই দেখায়।
- মুখ ঝটকায় খোলে, কয়েক ধাপে বন্ধ হয়; এক ধাপের ঝিলিক মসৃণ করা হয়।
- Phase 6-এর package (`rig` ছাড়া) এখনো valid ও আগের মতো আঁকা হয়। `validate_package` `rig` থাকলে যাচাই করে: অক্ষর, scene-এর ভেতরে সময়, fps।
- `render_hash` lip-sync ও setting ধরে, তাই setting বদলালে বা voice বদলালে আগের ভিডিও "outdated" হয়।

## Subtitle-এর অবস্থান (Phase 7)

Burned subtitle ছবির আকার-অনুযায়ী (`caption_layout`): 16:9 আগের মতো (নিচ থেকে 7%); 1:1 নিচ থেকে 8%; 9:16 নিচ থেকে 15% ও লেখা একটু বড় (চওড়ার 5.6%), কারণ ফোনের app-এর বোতাম নিচের অংশ ঢাকে।
Character-এর পা এই অংশের ওপরে দাঁড়ায় (`canvas.py`)।

## Batch rendering (Phase 8)

একসঙ্গে কয়েকটি project render: তালিকায় **Batches** (`/batches`) থেকে project বেছে quality ও কোথায় render (এই কম্পিউটারে বা GitHub) ঠিক করুন।

- **এক-এক করে, ক্রমানুসারে।** একটি local render আগে থেকেই সব core ব্যবহার করে, আর একসঙ্গে অনেকগুলো GitHub-এ পাঠালে বিনামূল্যের minutes দ্রুত ফুরোয়। তাই batch-এর item একটি শেষ হলে পরেরটি।
- **Render job তৈরি হয় item-এর পালা এলে**, শুরুতে নয়। তাই প্রতিটি project সেই মুহূর্তের অবস্থায় render হয়; এর মধ্যে আপনি হাতে একটি render শুরু করলে তা একই সারিতে (একই `JOBS` pool-এ) নিজের জায়গা নেয়, দুটি local render একসঙ্গে চলে না।
- **তৈরির সময় যাচাই।** যে project এখনো তৈরি নয় (storyboard অনুমোদিত নয়, voice নেই ইত্যাদি) সেটি `skipped` হয় কারণ সহ; কোনোটিই তৈরি না হলে 409 ও প্রতিটির কারণ। ভুল `quality`/`executor` ও GitHub সেটআপ না থাকলে আগেই 422/409।
- **একটি ব্যর্থ হলে বাকিরা চলে।** Item-এ কারণ লেখা থাকে। পালা আসার সময় project মুছে গেলে বা অননুমোদিত হয়ে গেলে সেই item `failed`, বাকিরা চলে।
- **অন্য render চলছে এমন project:** তা শেষ হওয়া পর্যন্ত item অপেক্ষা করে (`running`, job ছাড়া)।
- **থামানো।** `POST /api/render-batches/{id}/cancel`: শুরু না-হওয়া item `cancelled`, চলমান render থামানো হয়।
- **আবার।** `POST /api/render-batches/{id}/retry`: যা সফল হয়নি (`failed`, `cancelled`, `skipped`) তার নতুন batch, project-এর **এখনকার** অবস্থায়।
- **Batch-এর status সংরক্ষিত নয়, item থেকে হিসাব হয়:** `queued`, `running`, `succeeded`, `partial` (কিছু সফল, কিছু না), `failed`, `cancelled`। তাই restart-এর পরেও ঠিক থাকে।
- **API restart হলে** কেউ batch চালাচ্ছে না: শুরু না-হওয়া item `cancelled` হয় ("The API restarted..."); job পেয়ে যাওয়া item তার job-এর অনুসরণ করে (GitHub-এর job restart-এর পর আবার ধরা হয়, তার ফল পড়ার সময় item-এ বসে)। বাকিগুলো "Render the rest again"-এ।
- Batch-এর কোনো সর্বোচ্চ গণনা-সীমা: ৫০টি project।

| Method | Path | কাজ |
| --- | --- | --- |
| POST | `/api/render-batches` | `{ project_ids, quality, executor, name? }`; 202 |
| GET | `/api/render-batches` | সাম্প্রতিক 20টি (item ছাড়া) |
| GET | `/api/render-batches/{id}` | item ও প্রতিটির render job সহ |
| POST | `/api/render-batches/{id}/cancel` | থামানো |
| POST | `/api/render-batches/{id}/retry` | যা সফল হয়নি তার নতুন batch; 202 |

সীমা: একটি batch-এ একই project দুবার দেওয়া যায় না (422); batch-এর সব video একসঙ্গে zip করে নামানো নেই (প্রতিটি item-এ আলাদা Download)।

## Renderer

**ছবি।** প্রতিটি frame Phase 4-এর `render_frame` দিয়ে SVG হয় (camera, parallax, character-এর ওঠানামা `idle_seconds` দিয়ে), `pixel_size` দিয়ে লক্ষ্য মাপে; FFmpeg তা আঁকে। ভিডিও কয়েকটি টুকরোয় ভাগ:

- `body`: যে অংশ শুধু এক scene-এর; `head`/`tail`: পাশের scene-এর সঙ্গে ভাগ করা অংশ, যা `xfade` দিয়ে transition clip হয় (`fade` = fadeblack, `dissolve` = crossfade, `slide` = slideleft)।
- সব সীমা পূর্ণসংখ্যা frame নম্বর, পরম সময় থেকে হিসেব করা, তাই rounding জমে না; test-এ প্রতিটি frame ঠিক একবার আঁকা হয় (4টি frame rate-এ)।
- টুকরোগুলো `RENDER_WORKERS` (ডিফল্ট: CPU core, সর্বোচ্চ 4) সংখ্যক thread-এ সমান্তরালে encode হয়।
- শেষে একটি pass: টুকরো জোড়া, subtitle আঁকা, fade-in/out, audio যোগ, H.264 + AAC, `+faststart`।

**শব্দ।** Narration Python-এ scene-wav জুড়ে (প্রতিটি তার জায়গার দৈর্ঘ্যে পূরণ করে); music/ambient FFmpeg দিয়ে (`render_engine/synth.py`); mix-এ music narration-এর নিচে নামে (sidechain ducking); পুরো mix দুই pass-এ -16 LUFS-এ আনা হয় (মেপে একটি স্থির gain)। FFmpeg-এর এক-pass `loudnorm` ব্যবহার করা হয়নি: loudness range বড় হলে তা মুহূর্তে মুহূর্তে gain বদলায় ও চুপচাপ জায়গায় music তুলে দেয়।

**Subtitle।** `burned` = ছবিতে আঁকা (libass, ASS), `soft` = আলাদা track (mov_text), `both`, `off`। ফন্ট খোঁজা হয় `assets/fonts/`, তারপর system font; একটি ফন্ট নেওয়া হয় কেবল যদি তা subtitle-এর সব অক্ষর আঁকতে পারে (ফন্ট ফাইলের `cmap` পড়ে; FFmpeg নিজে অক্ষর না থাকলে কিছু বলে না, শুধু ফাঁকা বাক্স আঁকে)। কোনো ফন্ট না মিললে subtitle আপনা-আপনি `soft` হয় এবং UI/log-এ সতর্কবার্তা আসে।

**Quality** (render-প্রতি পছন্দ, project-প্রতি নয়):

| Preset | মাপ (16:9) | fps | কাজ |
| --- | --- | --- | --- |
| `preview` | 640 x 360 | 12 | সময় ও উচ্চারণ দ্রুত যাচাই |
| `standard` | 1280 x 720 | 24 | |
| `final` | 1920 x 1080 | 30 | চূড়ান্ত (ডিফল্ট) |

9:16 ও 1:1-এ একই scale (যেমন 9:16 final = 1080 x 1920)।

**যাচাই।** শেষে `ffprobe` দিয়ে ফাইল পড়ে দেখা হয়: codec, মাপ, frame সংখ্যা (পরিকল্পনার সঙ্গে ±1), দৈর্ঘ্য (timeline-এর সঙ্গে ±0.25 s)। না মিললে render ব্যর্থ।

## Job

Render মিনিট লাগে, তাই API সঙ্গে সঙ্গে 202 দেয় আর একটি worker thread কাজ করে (একসময়ে একটি render; project-প্রতিও একটি)।
Job `render_jobs` table-এ: `queued -> running -> succeeded | failed | cancelled`, `stage`, `progress` (0 থেকে 1), log (শেষ 20,000 অক্ষর), `executor` (`local` বা `github`) ও `external_id` (GitHub run id; `github` job-এর)। GitHub job-এর কথা `docs/github-actions.md`-এ।
Cancel থামে FFmpeg-কে বন্ধ করে (সেকেন্ডের কম সময়ে), অসম্পূর্ণ ফাইল মুছে। API restart হলে অসম্পূর্ণ job `failed` ("The API restarted...") হয়ে যায়।

ডিস্কে: package `storage/render/<project>/<job>/package` (job শেষ হলেই মোছা), ফল `storage/exports/<project>/<job>/`: `video.mp4`, `narration.wav`, `captions.srt`, `storyboard.jpg` (প্রতি scene-এর একটি ছবির sheet), `project.json`, `render.log`। প্রতি project-এর শেষ 5টি সফল render রাখা হয়।

## API

| Method | Path | কাজ |
| --- | --- | --- |
| GET | `/api/projects/{id}/render` | Render সম্ভব কি না (checklist), timeline, settings, quality তালিকা, চলমান ও শেষ render, `latest_is_current` |
| PUT | `/api/projects/{id}/render/settings` | `subtitles`, `music`, `music_file`, `music_volume`, `ambience`, `ambience_volume` (যেগুলো পাঠানো হয় শুধু সেগুলো বদলায়) |
| POST | `/api/projects/{id}/render` | `{"quality": "preview"|"standard"|"final"}`; 202। 409 যদি voice/approval না থাকে বা render চলছে |
| GET | `/api/render-jobs/{job_id}` | অবস্থা ও অগ্রগতি |
| GET | `/api/render-jobs/{job_id}/log` | Log (text) |
| POST | `/api/render-jobs/{job_id}/cancel` | থামানো |
| POST | `/api/render-jobs/{job_id}/retry` | একই quality-তে আবার, project এখন যেমন আছে তা দিয়ে |
| GET | `/api/projects/{id}/exports` | শেষ সফল render-এর ফাইল |
| GET | `/api/render-jobs/{job_id}/files/{name}` | ফাইল; `Range` সমর্থিত (`<video>` seek করতে পারে); `?download=true` ডাউনলোড |

Render শুরু করতে লাগে: Storyboard approved, সব scene-এর voice ready (outdated নয়), FFmpeg-এ `libx264`, `aac` ও `librsvg`।

## Command line

Web app ছাড়াই package থেকে:

```bash
cd apps/api
python -m app.render_engine.cli PACKAGE_DIR OUT_DIR --quality preview
python -m app.render_engine.cli PACKAGE_DIR OUT_DIR --validate-only
```

GitHub workflow একই renderer চালায় (`python -m app.render_engine.github_runner`, যা package নামিয়ে মিলিয়ে এই CLI-র কাজটাই করে); বিস্তারিত `docs/github-actions.md`।

## Music ও ফন্ট

- `assets/music/`-এ `.mp3 .wav .ogg .m4a .flac` রাখলে UI-তে বাছা যায়; ভিডিওর দৈর্ঘ্যে loop হয়, দুই প্রান্তে fade, loudness সমান করা। নিজের music-এর license আপনাকে যাচাই করতে হবে।
- `assets/fonts/`-এ বাংলা-সক্ষম ফন্ট রাখুন (যেমন Hind Siliguri বা Noto Sans Bengali, দুটোই OFL)। এই ফোল্ডার আগে খোঁজা হয়, এবং ফন্ট package-এর ভেতরে যায়, তাই Phase 6-এর runner-এও (যার কোনো বাংলা ফন্ট নেই) subtitle ঠিক আঁকা হবে। ফন্ট repo-তে যোগ করা হয়নি: license আপনার যাচাই করা দরকার।

## পরিমাপ ও সীমা

- Generated music ও ambient sound কান দিয়ে যাচাই করা হয়নি (আমি শুনতে পারি না); পরিমাপ দিয়ে যাচাই: দৈর্ঘ্য, stereo 48 kHz, loudness -16 LUFS ±1.5, ducking-এর সময় music প্রায় 10 dB নামে। Level-এর ধ্রুবক (`synth.py`, `timeline_engine/settings.py`) আপনার কানে ঠিক না লাগলে সেখানে বদলান।
- সময়: 11 s-এর 1080p/30 fps ভিডিও এক core-এর মেশিনে 49 s লেগেছে (প্রায় 4.4 গুণ)। বেশি core-এ দ্রুত হওয়ার কথা, কারণ টুকরোগুলো সমান্তরালে encode হয়; তা মাপা হয়নি (এখানে একটি core-ই ছিল)।

## Auto QA রিপোর্ট ও loudness (Phase 12-13)
Render শেষে `render_engine/qa.py` তৈরি ফাইলটিই পরীক্ষা করে (পরিকল্পনা নয়, ফাইল): **format** (মাপ, fps, h264/aac), **duration**, **loudness** (-14 LUFS ±1, true peak ≤ -1 dBTP, encode-এর পরের ফাইলে), **motion** (কত % frame আগেরটি থেকে আলাদা, লক্ষ্য ≥ 90%), **frames** (৮টি নমুনা: সব-কালো, সব-সাদা বা সমতল নয়), **captions** (আঁকা subtitle হলে cue-র সময়ে নিচের অংশে অক্ষরের pixel আছে কি না)।
- রিপোর্ট **render আটকায় না**: ব্যর্থ check সতর্কতা হয়ে `render.log`-এ ও Video অংশে "Automatic checks"-এ দেখা যায়। যে check করা গেল না তা `skipped` ("not checked"), পাস নয়।
- Motion-এর মাপ: ১/৪ মাপে luma-র গড় পার্থক্য > 0.003 হলে frame "চলমান"। Encode-করা স্থির ছবির পার্থক্য ঠিক 0, তাই সীমা নিরাপদ; test-এ স্থির ও চলমান কৃত্রিম ভিডিও দিয়ে যাচাই। **Camera-drift ও চরিত্রের idle (শ্বাস, পিটপিট) দুটোই গোনা হয়, আলাদা করে নয়।**
- Caption-পরীক্ষা সীমিত: cue-হীন মুহূর্ত পেলে তার সঙ্গে তুলনা, নইলে নিচের অংশে সাদা-ঘেঁষা pixel আছে কি না। **উজ্জ্বল পটভূমিতে ফাঁকি দিতে পারে।**
- Mix-এর মাপ `result.loudness`-এও (`within_target`, `master_peak_limit_dbtp`)। GitHub-এ render হলেও `result.json`-এ আসে।

## Polish (Phase 13)

Setting `polish` (ডিফল্ট চালু; বন্ধ করলে Phase 12-এর ছবিই, timeline-এ তার কোনো চিহ্ন থাকে না)। সব কিছু গল্প ও voice track থেকে নির্ধারিত, কিছু বানানো নয়। কোড: `visual_engine/polish.py` (pure function), plan তৈরি `render_engine/service.py`, প্রতিটি scene-ফাইলে `"polish"`।

| কী | কীভাবে |
| --- | --- |
| **প্রবেশ/প্রস্থান** | আগের scene-এ ছিল না এমন চরিত্র নিকটতম পাশ থেকে ০.৯ s-এ হেঁটে আসে (walk clip); পরের scene-এ নেই এমন চরিত্র শেষ ০.৯ s-এ বেরিয়ে যায়। প্রথম scene-এ প্রবেশ নেই, শেষ scene-এ প্রস্থান নেই। **বসা চরিত্র হাঁটে না**, বসার সময় ০.৫৫ s-এ সামান্য নেমে স্থির হয় |
| **মাথা ঘোরানো** | নীরব চরিত্রের মাথা মাঝেমধ্যে ≤7° কাত হয়ে ফেরে (প্রতি ৫-৮ s)। এটি মাথার কাত, সত্যিকারের পাশ-ফেরা নয় |
| **Emotion (সময়ের সঙ্গে)** | sad: রং ধীরে ফিকে (ধূসর wash ≤14%); hopeful: ওপর থেকে উষ্ণ আলো বাড়ে (≤26%); tense: vignette ধীরে স্পন্দিত; fearful: camera-র সামান্য কাঁপুনি (≤~5 px)। স্থির tint/vignette আগের মতোই |
| **Bubble** | সংলাপ `?`/`!`-এ শেষ হলে বক্তার মাথার ওপর speech bubble (লাইন শুরুতে); narration `?`/`!`-এ শেষ হলে মূল চরিত্রের ওপর thought bubble (শেষ কথাগুলোর সময়)। **ভেতরে শুধু চিহ্ন (? !), কোনো লেখা নয়**; পর্দায় না থাকা বক্তার bubble নেই |
| **Hook** | প্রথম ছবি ১.২ s-এ ২০% কাছ থেকে স্থির হয়; fade-in ০.৫→০.১৫ s |
| **শেষ** | fade-out ০.৯→১.৪ s, শেষ বিরতি ১.০→১.৮ s |
| **Title card** (`title_card`, ডিফল্ট বন্ধ) | প্রকল্পের শিরোনাম প্রথম ~২.৬ s |
| **Closing message** (`end_card_text`, ≤160 অক্ষর) | আপনার নিজের লেখা, শেষ কথার পর; শেষ বিরতি ৩.০ s। Card libass-এ আঁকা (subtitle-এর ফন্ট ও shaping), তাই বাংলা যুক্তাক্ষর ঠিক। ফন্ট না পেলে card বাদ ও সতর্কতা, render ব্যর্থ নয় |
| **নতুন transition** | `whip` (০.৩ s, দ্রুত পাশ-টান), `zoom` (০.৫৫ s, zoom-through), `flash` (০.৭ s, সাদা fade)। **শুধু আপনি storyboard-এ বাছতে পারেন; LLM-এর prompt-এ এগুলো নেই** (prompt আগের মতোই, cache অটুট) |
| **Transition-এ SFX** | polish চালু ও Sound effects চালু থাকলে `whip`/`zoom`-এ `whoosh` কাটার ঠিক আগে; ফাইল না থাকলে `missing`-এ রিপোর্ট |

**zoom-through নিজে লেখা:** FFmpeg-এর `zoomin` transition-এর মাঝের frame প্রায় সাদা ও সমতল (spread ০.০) এবং Auto QA-র `frames` check তা ধরেছিল। তাই `frames.zoom_through_expr()` (xfade `custom` expression: বেরোনো ছবি ঢুকে যায়, আসা ছবি বড় থেকে স্থির হয়, মাঝখানে cross-fade)। Test প্রতিটি transition-এর মাঝের frame-এ contrast মাপে।

**QA-র সঙ্গে সম্পর্ক:** পুরো polish-সহ আসল preview render-এ motion 100%, frames "৮টি নমুনায় ছবি আছে"।
