# GitHub Actions-এ render (Phase 6)

"Render on GitHub" চাপলে আপনার মেশিন ভিডিও আঁকে না: package GitHub-এ গিয়ে একটি Actions runner-এ MP4 হয়, আর ভিডিও আপনার এখানে ফিরে আসে (একই Latest video, download ও log জায়গায়)। কোনো AI model বা AI API এখানে চলে না; runner শুধু frame আঁকে আর FFmpeg দিয়ে encode করে। "This computer" বাছলে আগের মতোই এই মেশিনে render হয়; দুটোর ফল একই ধরনের।

## কীভাবে কাজ করে

```text
আপনার মেশিন (API)                                 GitHub
1. package বানায়, validate করে, zip করে (SHA-256)
2. zip-কে একটি release-এর asset হিসেবে তোলে  ------->  release stvas-render-<job>
3. workflow চালু করে (job id, quality, checksum) ---->  .github/workflows/render-video.yml
4. প্রতি 10 s-এ run-এর অবস্থা জিজ্ঞেস করে  <---------  runner: package নামায়, checksum মেলায়,
                                                        render করে, result artifact-এ তোলে
5. artifact নামায়, storage/exports-এ বসায়
6. release, tag ও artifact GitHub থেকে মোছে
```

GitHub কখনো আপনার মেশিনকে ডাকে না, তাই মেশিন router-এর পেছনে থাকলেও চলে। Package কেন release asset: workflow input-এ ফাইল পাঠানো যায় না, আর artifact বাইরে থেকে তোলা যায় না। Release asset-এর সীমা প্রতি ফাইল 2 GiB। (Release asset Actions-এর artifact কোটায় গোনা হয় না বলে আমার ধারণা, কিন্তু এর আলাদা হিসাব নথিতে দেখে নিশ্চিত হইনি।)

Run-এর স্টেপ (checkout, Python, FFmpeg, render, upload) দেখে API অগ্রগতি দেখায়। Render স্টেপের ভেতরের অগ্রগতি (frame কতদূর) পেতে callback লাগে (নিচে); না থাকলে বার ওই স্টেপে থেমে থেকে শেষে লাফ দেয়।

## একবারের setup

1. **Repository।** পুরো প্রজেক্ট (`apps/api` ও `.github/workflows/render-video.yml` সহ) একটি GitHub repository-র `main` branch-এ push করুন। Workflow ফাইল সেই branch-এ থাকতেই হবে, নইলে GitHub চালু করতে পারে না। **Private repository নিন:** Package-এ আপনার গল্পের লেখা ও voice-over থাকে, আর public repository-তে release asset ও artifact render চলাকালীন যে কেউ নামাতে পারে।
2. **Token।** GitHub, Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token। Repository access: **Only select repositories**, শুধু এই repository। Repository permissions: **Actions: Read and write** আর **Contents: Read and write** (Metadata: Read-only নিজে থেকে আসে)। মেয়াদ রাখুন, আর শেষ হলে নতুন বানান। Token অন্য কোথাও লাগে না।
3. **`.env`।** `.env.example`-এর "Rendering on GitHub" অংশ নকল করে অন্তত দুটি দিন:

   ```text
   GITHUB_RENDER_TOKEN=github_pat_...
   GITHUB_RENDER_REPO=myname/story-to-video
   ```

   API restart করুন। `.env` git-এ যায় না (`.gitignore`-এ আছে); token কখনো commit করবেন না।
4. **পরীক্ষা।** Project-এর Video অংশে "GitHub" বেছে **Check the connection** চাপুন। এটি দেখে token repository, branch ও workflow দেখতে পায় কি না। **এটি write permission পরীক্ষা করতে পারে না** (তা করতে কিছু বানাতে হবে); তা প্রথম render-এই ধরা পড়বে, "GitHub refused this ... permission" বার্তায়।
5. প্রথমে **Preview** quality-তে একটি ছোট গল্প render করে দেখুন।

## Environment variable

| নাম | ডিফল্ট | কাজ |
| --- | --- | --- |
| `GITHUB_RENDER_TOKEN` | (খালি) | উপরের token। খালি থাকলে GitHub render বন্ধ |
| `GITHUB_RENDER_REPO` | (খালি) | `owner/name` |
| `GITHUB_RENDER_REF` | `main` | যে branch-এ workflow চলবে |
| `GITHUB_RENDER_WORKFLOW` | `render-video.yml` | workflow ফাইলের নাম |
| `GITHUB_RENDER_API_URL` | `https://api.github.com` | GitHub Enterprise Server হলে বদলান |
| `GITHUB_RENDER_POLL_SECONDS` | `10` | run কত সেকেন্ড পরপর দেখা হবে |
| `GITHUB_RENDER_TIMEOUT_MINUTES` | `120` | এর মধ্যে না শেষ হলে run থামিয়ে job ব্যর্থ। Workflow-র নিজের `timeout-minutes: 120` সীমার সঙ্গে মেলানো |
| `GITHUB_CALLBACK_URL`, `GITHUB_CALLBACK_SECRET` | (খালি) | ঐচ্ছিক live progress, নিচে দেখুন |

Token কোথাও log, UI বা error বার্তায় আসে না (test দিয়ে যাচাই করা)।

## খরচ ও সীমা

GitHub-এর নথি (docs.github.com, Actions billing) অনুযায়ী, লেখার সময়ে: **public repository-তে** standard runner-এর minute বিনামূল্যে। **Private repository-তে** Free plan-এ মাসে 2,000 minute ও 500 MB artifact (ও Packages) storage। Job সর্বোচ্চ 6 ঘণ্টা চলতে পারে; আমরা 120 minute-এ আটকাই। এই সংখ্যা বদলাতে পারে: আপনার plan-এর বর্তমান সীমা repository-র Settings, Billing-এ দেখে নিন।

এই সীমার জন্য কী করা আছে: Artifact `retention-days: 2` আর ফল নামানোর পরপরই API তা GitHub থেকে মোছে (500 MB কোটা বাঁচাতে)। Release ও tag-ও প্রতি job শেষে মোছা হয়। একটি render-এ কত minute লাগবে তা মাপা হয়নি (নিচে "যাচাই হয়নি" দেখুন); Preview দিয়ে শুরু করে `Done in ... s` লাইন (log-এ) দেখে আন্দাজ করুন।

## যা ঘটে যখন কিছু ভুল হয়

| ঘটনা | কী হয় |
| --- | --- |
| Render ব্যর্থ (বাংলা ফন্ট নেই, package ভুল, FFmpeg ব্যর্থ) | Runner কারণ লিখে `result.json`-এ, workflow সবসময় তা artifact-এ তোলে; job-এ সেই কারণ ও runner-এর log দেখায়। Release মোছা হয়। **Render again** নতুন job ও নতুন run বানায় |
| Runner ফল না রেখেই মরে গেল | "The GitHub run ended with 'failure' and left no result" ও run-এর লিঙ্ক। লিঙ্কে GitHub-এর নিজের log |
| Stop চাপলেন | API GitHub-এর run বাতিল করে (`cancel`), release মোছে, আংশিক ফাইল মোছে। GitHub 90 s-এর মধ্যে না থামলেও job `cancelled` হয় |
| 120 minute পার | run থামানো হয়, job ব্যর্থ |
| GitHub-এ API কয়েকবার সাড়া দিল না | প্রতি call 3 বার চেষ্টা করে (2 s, 4 s অপেক্ষা), আর টানা 5 বার run দেখা ব্যর্থ হলে তবেই job ব্যর্থ। 401 (token বাতিল) সঙ্গে সঙ্গে ব্যর্থ |
| Rate limit | GitHub যত সেকেন্ড বলে তত অপেক্ষা করে আবার চেষ্টা (সর্বোচ্চ 60 s) |
| **API restart** (যেমন `--reload`) | GitHub-এ শুরু হয়ে যাওয়া job `running` থাকে, restart-এর পর API run-টি আবার অনুসরণ করে ফল আনে। শুরু হওয়ার আগের job `failed` হয় |
| API মরে গেল package তোলা ও workflow চালুর মাঝখানে | অনাথ release থেকে যেতে পারে (`stvas-render-<job>`)। Repository-র Releases পাতা থেকে হাতে মুছুন। Job-এর log-এও মোছার সময় ব্যর্থ হলে এটি লেখা থাকে |

## ঐচ্ছিক: live progress (callback)

`GITHUB_CALLBACK_URL` (এই API-র সর্বজনীন ঠিকানা) ও `GITHUB_CALLBACK_SECRET` (লম্বা এলোমেলো মান, যেমন `python -c "import secrets; print(secrets.token_urlsafe(32))"`) দিলে, আর **একই মান** repository-র Settings, Secrets and variables, Actions-এ `STVAS_CALLBACK_SECRET` নামে রাখলে, runner প্রতি 2 সেকেন্ডে `POST /api/render-callbacks/github` করে frame-এর অগ্রগতি ও log জানায়।

- প্রতি অনুরোধে সময় ও `HMAC-SHA256(secret, সময় + "." + body)` থাকে; secret পাঠানো হয় না; 10 minute-এর বেশি পুরোনো বা ভুল সই বাতিল। সই ছাড়া endpoint 401 দেয় (secret না থাকলে 404)।
- Callback শুধু অগ্রগতির বার ও log বাড়াতে পারে, বার পিছোতে পারে না, আর **কোনো job শেষ করতে পারে না**: সফল না ব্যর্থ তা সবসময় GitHub-কে জিজ্ঞেস করে ঠিক হয়। তাই সই চুরি গেলেও ভুয়া ভিডিও বা ভুয়া "সফল" বসানো যায় না।
- Callback না পৌঁছালে (tunnel বন্ধ) runner তিনবার চেষ্টা করে নিজেই বন্ধ করে দেয়; render চলতে থাকে।

**নিরাপত্তা সতর্কতা:** এই API-তে কোনো login নেই। Tunnel (ngrok, cloudflared) দিয়ে পুরো API খুলে দিলে প্রজেক্ট, গল্প ও ভিডিও সবার জন্য খোলা হয়ে যায়। Callback চালাতে চাইলে এমন proxy ব্যবহার করুন যা বাইরে থেকে শুধু `/api/render-callbacks/github` পর্যন্ত পৌঁছাতে দেয়। নিশ্চিত না হলে callback বাদ দিন; কিছু হারায় না, শুধু বার মোটা ধাপে চলে।

## Workflow ও কোডের চুক্তি

Workflow-র নাম ও input আর কোডের নাম মিলতে হবে। এটি test দিয়ে ধরা হয় (`tests/test_github_remote.py`, `WorkflowContractTests`): dispatch-এর input = workflow-র input; স্টেপের নাম = `github_remote.STEPS`; artifact-এর নাম `render-<job>`; Runner-এর দরকারি environment variable = workflow স্টেপের `env`; runner-এর import-এ শুধু standard library (তাই runner-এ কিছু `pip install` করতে হয় না)। স্টেপের নাম বদলালে `STEPS`-ও বদলান।

Runner নিজে:

```bash
cd apps/api
python -m app.render_engine.github_runner      # environment variable workflow-র মতো
```

## সমস্যা হলে

| বার্তা | কারণ |
| --- | --- |
| "GitHub did not accept the token" (401) | Token ভুল বা মেয়াদ শেষ |
| "GitHub refused this ... permission" (403) | Token-এ Actions বা Contents-এর write নেই, বা token অন্য repository-র |
| "GitHub could not find it" (404) | `GITHUB_RENDER_REPO` ভুল, token repository দেখতে পায় না, বা workflow ফাইল সেই branch-এ নেই |
| "No ref found for: ..." | `GITHUB_RENDER_REF` ভুল branch |
| "Unexpected inputs provided" | Repository-র workflow ফাইল এই code-এর চেয়ে পুরোনো বা নতুন; ফাইলটি আবার push করুন |
| "The workflow ... is disabled" | Repository-র Actions পাতায় workflow চালু করুন |
| "its run did not appear" | Workflow চালু হয়েছে কিন্তু run খুঁজে পাওয়া যায়নি; Actions পাতা দেখুন |
| "checksum differs" | Package তোলা ও নামানোর মাঝে ফাইল বদলেছে; আবার render করুন |

## যাচাই হয়নি

এই code **কখনো আসল GitHub-এর সঙ্গে চলেনি** (এখানে network বন্ধ)। GitHub API-র আকার (release, upload, dispatch, runs, jobs, artifacts, redirect) নথি থেকে পড়ে লেখা হয়েছে; test চলেছে নিজেদের তৈরি নকল GitHub দিয়ে, যা আসল runner কোড ও আসল workflow ফাইলের `env` দিয়ে চলে, কিন্তু GitHub নিজে নয়। তাই প্রথম আসল render-এ এই জায়গাগুলোয় অমিল ধরা পড়তে পারে: Actions-এর version (`checkout@v6`, `setup-python@v6`, `upload-artifact@v7`), Ubuntu runner-এ FFmpeg-এর `apt` সংস্করণে `librsvg` থাকা, token-এর ঠিক কোন permission লাগে, আর `workflow_dispatch`-এর `return_run_details` উত্তর। কোনোটি ভুল হলে job-এর log ও run-এর লিঙ্কে কারণ পাবেন।
