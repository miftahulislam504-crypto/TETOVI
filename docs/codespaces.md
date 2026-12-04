# Codespaces-এ চালানো (ফোন থেকে)

এই পাতা বলে: নতুন Codespace খুলে কী কী হয়, প্রতিবার কীভাবে চালু করবেন, আর কিছু আটকালে কী করবেন। সব কমান্ড repo-র মূল ফোল্ডার থেকে।

## ১. নতুন Codespace বানালে নিজে নিজে যা হয়

`.devcontainer/devcontainer.json` Codespace বানানোর সময় `bash scripts/setup.sh` চালায়। এটি:

- FFmpeg install করে (libx264, AAC, SVG ছবি, caption আঁকার libass সহ);
- Python package (`apps/api/requirements-dev.txt`) ও web package (`npm ci`) নামায়;
- `apps/api/.env` ও `apps/web/.env.local` বানায় (`.env.example` থেকে);
- Codespace-এর নিজস্ব ঠিকানা বসিয়ে দেয়: web app API-কে ডাকে `https://<codespace-নাম>-8000.app.github.dev`-এ, আর API সেই web ঠিকানাকে ঢুকতে দেয় (`CORS_ORIGINS`);
- শেষে System check চালায়।

বাংলা subtitle-এর ফন্ট (Hind Siliguri) repo-তেই আছে (`assets/fonts/`), আলাদা install লাগে না।

Codespace প্রতিবার চালু হলে `python3 scripts/doctor.py --quiet` চলে: সব ঠিক থাকলে কিছু ছাপে না, কিছু ভাঙলে কারণ ও করণীয় ছাপে। হাতেও চালানো যায়:

```bash
python3 scripts/doctor.py          # পুরো রিপোর্ট
python3 scripts/doctor.py --quiet  # শুধু যা ঠিক নেই
```

FFmpeg বা কোনো package হারিয়ে গেলে: `bash scripts/setup.sh` (বারবার চালানো নিরাপদ)।

## ২. প্রতিবার চালু করার ধাপ

দুটি terminal লাগবে।

**Terminal ১: API**

```bash
cd apps/api
uvicorn app.main:app --reload --env-file .env
```

**Terminal ২: web app**

```bash
cd apps/web
npm run dev
```

তারপর Ports ট্যাবে `3000` (Web app)-এর পাশের লিংক খুলুন।

## ৩. Port 8000 "Public" করা (সবচেয়ে সাধারণ আটকানো)

Browser-এ web app (`...-3000...`) API-কে (`...-8000...`) অন্য ঠিকানা হিসেবে ডাকে। Port **Private** থাকলে GitHub সেই ডাকে লগইন চায়, আর পাতা "API offline" বা CORS ত্রুটি দেখায়। সমাধান:

1. VS Code-এর **Ports** ট্যাব খুলুন;
2. `8000` (API) লাইনে চেপে ধরুন বা ডান ক্লিক করুন;
3. **Port Visibility → Public** বাছুন।

এরপর পাতার ওপরের **System check** বারে "Check again" চাপুন। (Public port যে-কেউ ঠিকানা জানলে খুলতে পারে; কাজ শেষে আবার Private করে দিন, বা Codespace বন্ধ করুন।)

## ৪. পাতার ওপরের System check

- **সবুজ/ভরা বিন্দু:** সব ঠিক। বিন্দু ফাঁপা ও লেখা "problem": কোনো দরকারি জিনিস নেই। "Details" চেপে প্রতিটির কারণ ও "What to do" দেখুন।
- **Optional (warning):** ঐচ্ছিক জিনিস, যেমন GitHub-এ render বা আসল voice। এগুলো না থাকলেও গল্প থেকে storyboard বানানো যায়।
- Generate বাটন ধূসর হলে কারণ ওই বাটনের জায়গাতেও লেখা থাকে।

## ৪ক. পাতা থেকে Codespace বন্ধ করা ("Stop Codespace")

Codespace নিজে বন্ধ না করলে সে আপনার বিনামূল্যের ঘণ্টা খরচ করতে থাকে। Codespace-এর ভেতরে পাতার ওপরে একটি সরু বার দেখায় ও **Stop Codespace** বোতাম থাকে। Codespace-এর বাইরে (নিজের কম্পিউটারে) বারটি দেখায় না।

বোতাম কাজ করার জন্য একটি আলাদা token লাগে (Codespace-এর নিজের token এ কাজের জন্য যথেষ্ট না-ও হতে পারে, তাই আলাদা secret):

1. GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → নতুন token। Repository হিসেবে এই project-এর repo, আর Repository permissions-এ **Codespaces lifecycle admin: Read and write** দিন।
2. GitHub → Settings → Codespaces → **Secrets** → New secret: নাম `CODESPACE_STOP_TOKEN`, মান ওই token; Repository access-এ এই repo।
3. Codespace নতুন করে খুলুন (secret শুধু নতুন করে খোলা বা restart-করা Codespace-এ আসে), তারপর API চালু করুন। `CODESPACE_NAME` GitHub নিজেই বসায়।

Token না থাকলে বারটি বলে কোন setting বাকি। **কাজ চলছে এমন অবস্থায় বন্ধ করলে** (এই computer-এ চলা render, শুরু হয়নি এমন batch item, চলতে থাকা গল্প-বিশ্লেষণ) বোতাম কী হারাবে তা দেখিয়ে জিজ্ঞেস করে; আপনি চাইলে তবুও বন্ধ করতে পারেন। GitHub Actions-এ চলতে থাকা render এতে বাধা পায় না, সেটি Codespace ছাড়াই চলে।

পাতা অন্য কোনো সাইট থেকে এই অনুরোধ পাঠাতে পারে না: শুধু `CORS_ORIGINS`-এ লেখা ঠিকানার পাতাই পারে।

## ৫. Ollama (ছোট model-এর সতর্কতা)

Codespace-এ Ollama নিজে থেকে থাকে না:

```bash
INSTALL_OLLAMA=1 bash scripts/setup.sh   # একবার
ollama serve                              # একটি terminal-এ চালু রাখুন
ollama pull qwen2.5:7b                    # আরেক terminal-এ
```

`apps/api/.env`-এ `OLLAMA_MODEL` যা, সেটিই API ব্যবহার করে। **3B model (`qwen2.5:3b`) শুধু ছোট ইংরেজি ট্যাগের জন্য**: বাংলা গল্পে শব্দ ভাঙে ও বাক্য পুনরাবৃত্তি করে। পাতার model সূচকে ও System check-এ এটি লেখা থাকে। 7B বা তার বেশি model চেষ্টা করার মতো, তবে গল্পের মান Phase 10 পর্যন্ত মাপা হয়নি। 2-core Codespace-এ বড় model ধীর: এখন analyze পেছনে চলে, তাই পাতা আটকায় না (অগ্রগতি দেখা যায়, **Stop** চাপা যায়)।

## ৬. পাতা বন্ধ করলে বা reload করলে

Analyze শুরু হওয়ার পর পাতা reload করলে চলমান কাজ নিজে থেকে ফিরে আসে (অগ্রগতি দেখায়)। API নিজে restart হলে চলমান কাজ "failed: API restarted" হয়ে যায়: আবার চালান।

## ৭. Remotion spike (Phase 9.8)

GitHub-এর **Actions** ট্যাবে **Remotion spike** বেছে **Run workflow** চাপুন। এটি ১০ সেকেন্ডের পরীক্ষা-ভিডিও ও ৬০ সেকেন্ডের গতি-পরীক্ষা আঁকে, মাপে, আর ভিডিও ও still ছবি artifact হিসেবে রাখে। কীভাবে পড়বেন: `Progress.md`-এর Phase 9 অংশ।

## ৮. TTS bake-off (Phase 9.9)

`docs/voice-bakeoff.md` দেখুন।
