# বাংলা voice bake-off (Phase 9.9)

লক্ষ্য: কোন **local** বাংলা voice ব্যবহার করা যায়, তা মেপে ও শুনে ঠিক করা। Phase 12-এর voice-পরিকল্পনা এই ফলের ওপর নির্ভর করে। প্রোগ্রাম মাপে: গতি, memory, disk। উচ্চারণ ও স্বাভাবিকতা শুধু আপনি শুনে বলতে পারবেন।

## কোন প্রার্থী এখন মাপা যায়

| প্রার্থী | adapter | অবস্থা |
| --- | --- | --- |
| Piper `bn_BD` (google, medium) | আছে (`engine: piper`) | মাপা যায় |
| Meta MMS বাংলা (`facebook/mms-tts-ben`) | আছে (`engine: mms`) | মাপা যায়, কিন্তু license CC-BY-NC: **শুধু অবাণিজ্যিক পরীক্ষায়** |
| AI4Bharat Indic Parler-TTS | **নেই** | Phase 12-এ adapter লাগবে; আগে model card-এ license দেখতে হবে |
| IndicF5 | **নেই** | weights gated, বাণিজ্যিক শর্ত অস্পষ্ট: মূল model card না দেখা পর্যন্ত নয় |

Parler/IndicF5 মাপতে আলাদা adapter (`apps/api/app/tts/`) বানাতে হবে। সেটি Phase 12-এর কাজ; Piper ও MMS-এর ফল দেখে আগে ঠিক হবে সেটি দরকার কি না।

## Piper চালানো (Codespace-এ)

```bash
INSTALL_PIPER=1 bash scripts/setup.sh        # piper-tts install
mkdir -p models/piper && cd models/piper
# Piper-এর voice সংগ্রহ Hugging Face-এ। নিচের ঠিকানা Piper-এর সাধারণ ফোল্ডার-নিয়ম অনুযায়ী লেখা,
# এই পরিবেশ থেকে যাচাই করা যায়নি: 404 এলে https://huggingface.co/rhasspy/piper-voices/tree/main/bn দেখুন।
curl -L -O https://huggingface.co/rhasspy/piper-voices/resolve/main/bn/bn_BD/google/medium/bn_BD-google-medium.onnx
curl -L -O https://huggingface.co/rhasspy/piper-voices/resolve/main/bn/bn_BD/google/medium/bn_BD-google-medium.onnx.json
cd ../..
cp models/voices.example.json models/voices.json   # যদি আগে না থাকে; `piper-bn-google` এন্ট্রি এতে আছে
```

Voice-এর **license** আপনি ব্যবহারের আগে ওই voice-এর `MODEL_CARD`-এ দেখে নেবেন। তারপর, প্রতিটি voice আলাদা process-এ (যাতে memory-র সংখ্যা ওই voice-এর নিজের হয়):

```bash
cd apps/api
python -m tools.benchmark_tts --voice piper-bn-google --set golden
```

## কী তৈরি হয়

`storage/benchmarks/piper-bn-google-golden/`-এ:

- `01-...wav` থেকে `06-...wav`: Golden Story-র ধরনের ছয়টি লাইন (প্রশ্ন, সংলাপ, প্রশ্নের সারি, সংখ্যা `২টা`, বাংলার ভেতরে ইংরেজি `My Life, My Rules`, লম্বা narration);
- `report.md`: প্রতি লাইনে audio-র দৈর্ঘ্য, সময়, real-time factor (১-এর নিচে মানে বাজানোর চেয়ে দ্রুত তৈরি), সঙ্গে model-এর disk size ও process-এর সর্বোচ্চ memory।

লাইনগুলো পরিকল্পনা থেকে নেওয়া নমুনা, গল্পের হুবহু লেখা নয় (`tools/benchmark_tts.py`-এর `GOLDEN`; আসল গল্প ঠিক হলে ওখানে বদলাবেন)। সাধারণ পরীক্ষা-বাক্যের জন্য `--set basic` (ডিফল্ট)।

## আপনার কাজ

প্রতিটি `.wav` শুনে `report.md`-এর **Pronunciation** ও **Naturalness** কলামে ১-৫ নম্বর লিখুন (ভুল উচ্চারণ ক-টি, সেটিও Notes-এ)। বিশেষ করে দেখুন: `২টা` "দুইটা" পড়ল কি না, `My Life, My Rules` কীভাবে পড়ল। ≥৪ হলে `models/voices.json`-এ ওই voice-এ `"verified": true` বসানো যায়।

## ফল Progress.md-এ

সংখ্যা ও আপনার নম্বর `Progress.md`-এর Phase 9 অংশে যাবে। **এই পরিবেশে (sandbox) Piper-এর voice file নামানো যায়নি** (Hugging Face এখানে বন্ধ), তাই কোনো আসল voice-এর সংখ্যা এখনও নেই: tool ও ছক প্রস্তুত, মাপা বাকি।

## ভারী model হলে

Codespace CPU-তে খুব ধীর হলে TTS আলাদা GitHub Actions workflow-এ চালানোর পরিকল্পনা আছে (`generate-voice.yml`, হাতে চালানো): সেটি তখনই বানানো হবে যদি মাপে দেখা যায় যে দরকার, কারণ এতে Actions minutes খরচ হয়।
