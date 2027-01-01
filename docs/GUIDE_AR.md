# دليل PulseOps: افهميه واشرحيه

ثلاث جلسات. جاوبي على أسئلة كل جلسة قبل فتح الحل.

---

## الجلسة 1: الصورة الكبيرة

تخيلي حارسًا يمر على المحلات كل 30 ثانية. إذا لقى محلًا مقفلًا يتأكد مرة ثانية، ثم يسجل الوقت ويتصل
بالمالك. وإذا فتح المحل يسجل الوقت ويبلغه.

- **API:** مكتب الاستقبال. تضيفين المحلات وتشوفين السجل.
- **Worker:** الحارس. برنامج منفصل يشتغل في الخلفية.
- **PostgreSQL:** الدفتر المشترك بينهما.

| المصطلح | المعنى | الفكرة |
|---|---|---|
| Uptime | نسبة التشغيل | كم بالمئة من الفحوصات نجحت |
| Percentile (p95) | المئين 95 | 95% من الطلبات أسرع من هذا الرقم. يكشف البطء الذي يخفيه المتوسط |
| Incident | حادثة | عطل مؤكد له بداية ونهاية |
| MTTR | متوسط وقت الاستعادة | كم نحتاج عادة حتى ترجع الخدمة |
| False alarm | إنذار كاذب | لذلك ننتظر فشلين متتاليين |

**أسئلة:**
1. لماذا الـ Worker منفصل عن الـ API؟
2. لماذا نسجل بداية العطل من **أول** فحص فاشل وليس من وقت الإنذار؟

<details><summary>الحل</summary>

1. لو كانا معًا، فصفحة بطيئة قد تؤخر الفحوصات، وانهيار أحدهما يوقف الآخر.
2. لأن الخدمة كانت متوقفة فعلًا منذ ذلك الوقت. الانتظار للتأكد لا يغير مدة العطل الحقيقية.
</details>

---

## الجلسة 2: أهم ثلاث أفكار هندسية

**1) `FOR UPDATE SKIP LOCKED`** (`worker.py`)
موظفان يأخذان مهام من نفس الطاولة. كل واحد يقفل الورقة التي أخذها، والثاني **يتخطاها** ويأخذ غيرها.
فنقدر نشغل أكثر من Worker دون تكرار، ودون Redis.

**2) Outbox** (`mailer.py`)
لو أرسلنا الإيميل مباشرة وكان خادم البريد متوقفًا، ضاع التنبيه. لذلك نكتبه في جدول **مع الحادثة في
نفس العملية (transaction)**، ثم نرسله بعدها ونعيد المحاولة إن فشل.

**3) SSRF** (`checker.py`)
المستخدم يعطينا رابطًا وخادمنا يزوره. ماذا لو كتب `http://100.100.100.200`؟ هذا عنوان داخلي في
Alibaba Cloud قد يكشف مفاتيح الخادم! لذلك نرفض كل العناوين الخاصة.

والأذكى: **DNS rebinding**. المهاجم يجعل اسم موقعه يشير لعنوان سليم وقت الفحص، ثم لعنوان داخلي وقت
الاتصال. الحل: نتصل بنفس العنوان الذي فحصناه، ولا نسأل مرتين.

**أسئلة:**
1. قاعدة البيانات تمنع حادثتين مفتوحتين لنفس الخدمة. لماذا لا نكتفي بالتحقق في Python؟
2. لماذا لا نتبع التحويلات (redirects)؟

<details><summary>الحل</summary>

1. قد يتحقق برنامجان في اللحظة نفسها ويجدان "لا توجد حادثة" فينشئان اثنتين. القاعدة وحدها تمنع ذلك يقينًا.
2. قد يكون الرابط الأول سليمًا ثم يحولنا إلى عنوان داخلي.
</details>

---

## الجلسة 3: التشغيل والنشر

`git push` ← اختبارات ← تشغيل النظام كاملًا وكسر خدمة حقيقية ← بناء الصور ← النشر على ECS ← فحص الموقع.

- **CI** يتأكد أن الكود سليم. **CD** ينشره تلقائيًا.
- **Image** نسخة جاهزة من البرنامج. نبنيها في GitHub ويحمّلها الخادم فقط، فيكفينا خادم صغير.
- **Caddy** الباب الوحيد المفتوح، ويجلب شهادة HTTPS بنفسه.

الخطوات في `DEPLOYMENT.md`.

---

## الجلسة 4: الإضافات الثلاث

**1) عدد فحوصات التعافي** (`incidents.py`)
خدمة "تشتغل وتطفي" كل دقيقة تفتح حادثة وتقفلها مرات كثيرة. إذا رفعنا عدد الفحوصات السليمة المطلوبة، ننتظر حتى
نتأكد أنها رجعت فعلًا. كل خدمة لها رقمها.

**2) Slack وDiscord** (`chat.py`)
الـ **webhook** رابط سري: كل ما نرسله إليه يظهر في القناة. من يملك الرابط يقدر يكتب فيها، لذلك نعامله مثل كلمة
المرور ولا نرجعه في الـ API أبدًا. والرسائل تنتظر في نفس الـ outbox مع الإيميلات.

**3) صفحة الحالة العامة** (`status.py`)
الصفحة الوحيدة التي تفتح دون تسجيل دخول. القاعدة: **كل شيء مخفي إلا ما اخترنا إظهاره**. لا رابط الخدمة، ولا سبب
العطل، ولا الملاحظات، ولا الإيميل.

**أسئلة:**
1. في الفحوصات نرفض العناوين الخاصة ونسمح بالباقي. لماذا في الـ webhook نسمح بـ Slack وDiscord فقط؟
2. لماذا لا نعرض سبب العطل للزوار؟
3. لماذا نحفظ تاريخ الـ 90 يومًا دقيقة واحدة بدل حسابه لكل زائر؟

<details><summary>الحل</summary>

1. في الفحوصات لا نعرف مسبقًا أي موقع سيراقبه المستخدم. في الـ webhook نعرف الوجهات الصحيحة، فالقائمة المحددة
   أقوى من قائمة الممنوعات.
2. جملة مثل "Status 503 instead of 200" أو ملاحظة عن قاعدة البيانات تساعد المهاجم ولا تفيد العميل.
3. وقت العطل يدخل زوار كثيرون معًا. استعلام ثقيل لكل زائر قد يوقف نظام المراقبة نفسه.
</details>

---

## مهامك

1. ~~فترة 10 دقائق~~ تمت.
2. **سهلة:** إذا اختار المستخدم فترة فحص أقصر من مدة الانتظار، تنزل مدة الانتظار تلقائيًا (`ServiceForm.tsx`).
3. **متوسطة:** استعادة كلمة المرور بالإيميل. انظري كيف يعمل رابط تأكيد الإيميل.
4. **متوسطة:** إعلان صيانة مجدولة يظهر في صفحة الحالة.

## أسئلة مقابلة

**How do you avoid false alarms?** An incident needs several bad checks in a row, two by default, and
two good ones to close. The trade-off is that alerts come a little later.

**What happens with two workers?** Each due monitor is locked by one transaction and skipped by the
other. A test runs both at once and checks that nothing is taken twice.

**What if the worker crashes during a check?** The next check is already booked, so one check is lost
and the monitor continues at its next time. That is acceptable for monitoring.

**Why not Redis or Celery?** PostgreSQL is enough at this size and keeps the check, incident and email in
one transaction. I would change it at thousands of checks per second.

**How does it scale?** One worker handled 1,000 monitors every 30 seconds in my test. Next steps: more
workers, then partitioning the checks table by month, then hourly summaries.

**Most serious security risk?** SSRF, because users choose what the server connects to.

**What must a public status page not show?** Addresses, error causes, internal notes and IDs. It has its own
response format, so a new private field cannot appear there by accident, and a test searches the answer for
private text.

**Who monitors the monitor?** The worker writes a heartbeat and the API reports if it stops. A full
server failure needs a check from outside.

## نقاط للسيرة الذاتية

استخدميها بعد فهم الكود وتنفيذ مهمتين على الأقل:

- Built PulseOps, an API monitoring and incident management platform (FastAPI, PostgreSQL, React) with
  scheduled health checks, automatic incident detection and email alerts.
- Designed an asynchronous worker using PostgreSQL row locking as its queue; one worker sustained 1,000
  monitors at 30-second intervals in a local load test.
- Protected server-side requests against SSRF and DNS rebinding, covered by automated tests.
- Set up CI that breaks a real service in Docker and verifies the alert, incident and recovery in a browser.

**لا تضيفي بعد:** "Deployed on Alibaba Cloud" إلا بعد النشر فعلًا. ولو سُئلتِ فالمشروع بُني بمساعدة الذكاء
الاصطناعي، واذكري ما أضفتِه بنفسك. وإن كان معك فريق فوضحي دورك أنتِ.
