# بوت مجوهرات ممدوح

يرد على عملاء واتساب بيزنس وماسنجر الصفحة لوحده، ويبعت لصاحب المحل على تليجرام:

- تنبيه فوري لما عميل يحتاج شخص (شراء، حجز، شكوى، صورة...).
- تقرير يومي الساعة 10 مساءً: عدد العملاء، سألوا عن إيه، مين محتاج متابعة، وكل الأسئلة.
- إجابة على أي سؤال يكتبه، زي "الناس سألت عن إيه النهارده؟".

لو حد من المحل رد على العميل بنفسه، البوت يسكت مع العميل ده 3 ساعات. (على واتساب ده بيشتغل في وضع Coexistence فقط.)

## التشغيل

### 1. معلومات المحل
املا `shop_info.md`. أي حاجة "غير محدد" البوت هيقول إن المحل هيرد عليها. المستودع عام، فاكتب اللي ينفع أي حد يشوفه.

### 2. تليجرام
1. كلم `@BotFather`، اكتب `/newbot`، وحط التوكن في `TELEGRAM_TOKEN`.
2. شغّل البوت وابعتله `/start`، هيرد برقم حسابك. حطه في `TELEGRAM_OWNER_CHAT_ID` وشغّله تاني.

### 3. السيرفر
محتاج سيرفر شغال دايمًا، عليه Docker ورابط HTTPS وقرص دائم. انسخ `.env.example` باسم `.env` واملاه على السيرفر، ومفتاح Claude من https://platform.claude.com.

```bash
docker build -f bot/Dockerfile -t mamdouh-bot .
docker run -d --restart unless-stopped --env-file .env -v mamdouh-data:/data -p 8000:8000 mamdouh-bot
```

أو على Railway: `railway.json` بيظبط البناء لوحده. ضيف Volume على `/data`، وحط المتغيرات في Variables.

اتأكد إن `https://<الدومين>/health` بيرجع `{"ok":true}`. شغّل نسخة واحدة فقط.

### 4. Meta
1. اعمل تطبيق Business على https://developers.facebook.com وضيف WhatsApp و Messenger.
2. انسخ App ID و App Secret إلى `.env`.
3. **واتساب:** ابدأ بالرقم التجريبي من Meta. انسخ Phone number ID، واعمل توكن دائم من System User بصلاحيات `whatsapp_business_messaging` و `whatsapp_business_management`.
4. **ماسنجر:** اربط الصفحة وانسخ Page ID و Page Token (صلاحية `pages_messaging`).
5. **Webhook:** الرابط `https://<الدومين>/webhook` و Verify Token هو `META_VERIFY_TOKEN`. اشترك في:
   - واتساب: `messages`، و `smb_message_echoes` لو Coexistence.
   - الصفحة: `messages`، `messaging_postbacks`، `message_echoes`.
6. قبل الرد على كل الناس، التطبيق محتاج يبقى Live ومعاه الصلاحيات المتقدمة (App Review).

> ⚠️ **ما تسجلش رقم المحل الحالي في Cloud API مباشرة**، لأنه ممكن يتفصل من تطبيق واتساب بيزنس. استخدم رقم جديد، أو اربطه بـ Coexistence عن طريق شريك معتمد من Meta بعد ما تتأكد إنه متاح لرقمك.

## الاختبارات

```bash
pip install -r bot/requirements.txt pytest httpx
python -m pytest bot
```
