# Project template (Phase 8)

Template হল নতুন project শুরু করার একটি সংরক্ষিত **সেটআপ**। এতে থাকে: ভাষা, ভিডিওর আকার (aspect ratio), target দৈর্ঘ্য, narrator voice, render settings (subtitle, music, ambient sound, character movement) ও emotion model। এতে **গল্প, character বা cast থাকে না**: সেগুলো একটি গল্পের নিজস্ব।

Template দিয়ে project বানালে একটি সাধারণ project তৈরি হয়, যাতে এই পছন্দগুলো করা আছে। সংযোগ থাকে না: পরে template বদলালে পুরোনো project বদলায় না, আর project বদলালে template বদলায় না।

## ব্যবহার

- **নতুন project:** "Start from a template" থেকে বাছুন। আকার ও target দৈর্ঘ্য template থেকে আসে (ঘর বন্ধ থাকে); ভাষা বদলানো যায়।
- **সংরক্ষণ:** project পাতার শেষে "Template" অংশে নাম দিয়ে "Save as template"। project-এর **এখনকার** পছন্দ নেওয়া হয়।
- **মোছা:** নতুন project পাতায় সংরক্ষিত template বাছলে "Delete this template"। এতে তৈরি project-এ প্রভাব নেই।

## Built-in template (স্থির, বদলানো বা মোছা যায় না)

| নাম | আকার | দৈর্ঘ্য | বিশেষত্ব |
| --- | --- | --- | --- |
| Widescreen story | 16:9 | খোলা | ডিফল্ট settings |
| Expressive story | 16:9 | খোলা | `contextual` emotion model |
| Vertical short | 9:16 | 60 s | music আস্তে (0.35), `contextual` |
| Square post | 1:1 | 45 s | music আস্তে (0.35) |
| Quiet narration | 16:9 | খোলা | music ও ambient sound বন্ধ, subtitle আলাদা track |

Built-in-এ ভাষা ও voice খোলা: ভাষা ব্যবহারের সময় বাছতে হয় (না দিলে 422)।

## যা ঘটে যখন template-এর কিছু প্রয়োগ করা যায় না

নতুন project ঠিকই তৈরি হয়, আর প্রতিটি বাদ পড়া জিনিসের জন্য একটি বার্তা (`notes`) আসে:

- Template-এর voice এখন install করা নেই, বা সে অন্য ভাষার (আপনি ভিন্ন ভাষা দিলে): project-এ voice বাছা হয় না।
- Template-এর music file আর `assets/music`-এ নেই: generated music নেওয়া হয়।

## API

| Method | Path | কাজ |
| --- | --- | --- |
| GET | `/api/templates` | built-in, তারপর সংরক্ষিতগুলো (নতুন আগে) |
| POST | `/api/templates` | `{ project_id, name, description? }`: project থেকে সংরক্ষণ (201); নাম আগে থাকলে 409 (বড়-ছোট হাতের অক্ষরে পার্থক্য নেই; built-in-এর নামও ধরা) |
| PUT | `/api/templates/{id}` | নাম বা description বদলানো (সংরক্ষিতগুলো; built-in 409) |
| DELETE | `/api/templates/{id}` | মোছা (204; built-in 409) |
| POST | `/api/templates/{id}/projects` | `{ title, story_text, language? }`: project তৈরি (201); `{ project, notes }` |

Template-এর settings বদলাতে চাইলে একটি project-এ বদলে নতুন নামে আবার সংরক্ষণ করুন।
