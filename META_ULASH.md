# Instagram, Facebook va Threads'ni ulash

| Platforma | Bot nima qiladi | Qanday ishlaydi |
|---|---|---|
| **Instagram** | Direct'ga javob beradi, mijozni CRM'ga yozadi, post kommentariyalariga javob beradi | Webhook (tunnel kerak) |
| **Facebook sahifa** | Messenger'ga javob beradi, mijozni CRM'ga yozadi, post kommentariyalariga javob beradi | Webhook (tunnel kerak) |
| **Threads** | Postlaringizga yozilgan javoblarga (kommentariyalarga) javob beradi | Bot har 3 daqiqada o'zi tekshiradi (tunnel kerak emas) |

> Threads API orqali Direct xabarlarga ulanib bo'lmaydi, Meta bunday imkon bermaydi.

**Bot nimalarga e'tibor beradi:**
- Narxni ochiq kommentariyada yozmaydi, mijozni Direct yoki Messenger'ga chaqiradi.
- Xodim Facebook sahifa Inbox'idan mijozga o'zi yozsa, bot shu mijozga 6 soat jim turadi.

🔐 **Hamma kalit va tokenlar faqat [`.env`](.env) fayliga yoziladi.** Ularni chatga yozmang.

---

## 0. Tayyorgarlik (bir marta)

1. **Instagram** Professional (Biznes) akkaunt bo'lishi kerak.
   - Instagram → Sozlamalar → **Xabarlar va hikoyalarga javoblar** → **Xabar so'rovlari** → **Ulangan vositalar** bo'limida **Xabarlarga kirishga ruxsat** ni yoqing.
2. **Facebook sahifa**ning admini bo'lishingiz kerak.
3. Meta Developer akkauntini oching: https://developers.facebook.com → **Get Started**.
4. **My Apps** → **Create App** → nomi `ASMO CRM`. Use case'lardan quyidagilarni tanlang:
   - **Manage messaging & content on Instagram**
   - **Engage with customers on Messenger from Meta**
   - **Manage everything on your Page**
   - **Access the Threads API**. Agar Threads boshqa use case'lar bilan birga qo'shilmasa, Threads uchun alohida ilova oching, masalan `ASMO Threads`. Bu ham ishlaydi.

---

## 1. Tunnelni yoqish (Instagram va Facebook uchun)
```powershell
cd "D:\CRM AI Agent\agent"; docker compose --profile instagram up -d
```
Tunnel manzilini olish:
```powershell
cd "D:\CRM AI Agent\agent"; docker compose --profile instagram logs tunnel | Select-String trycloudflare
```
Chiqqan `https://....trycloudflare.com` manzilini quyidagi bosqichlarda `<TUNNEL>` o'rniga yozasiz.

---

## 2. Instagram
1. Ilovada **Instagram** → **API setup with Instagram login** bo'limini oching.
2. **Generate access tokens** → akkauntingizni qo'shing → **Generate token** ni bosing. Tokenni `.env` dagi `INSTAGRAM_ACCESS_TOKEN=` qatoriga qo'ying.
3. Shu sahifadagi **Instagram app secret** ni `INSTAGRAM_APP_SECRET=` qatoriga qo'ying.
4. **Configure webhooks** bo'limida:
   - Callback URL: `<TUNNEL>/instagram/webhook`
   - Verify token: `.env` dagi `INSTAGRAM_VERIFY_TOKEN` qiymati
   - Webhook fields: **messages** va **comments** ga obuna bo'ling.

## 3. Facebook sahifa
1. **App settings → Basic** bo'limida:
   - **App ID** ni `FACEBOOK_APP_ID=` qatoriga yozing;
   - **App secret** ni (Show bosib) `FACEBOOK_APP_SECRET=` qatoriga yozing.
   - ⚠️ Bu secret Instagram app secret'idan **boshqa**.
2. Graph API Explorer'ni oching: https://developers.facebook.com/tools/explorer
   - O'ng tomonda ilova sifatida `ASMO CRM` ni tanlang → **Get User Access Token**.
   - Ruxsatlarni belgilang: `pages_show_list`, `pages_messaging`, `pages_manage_metadata`, `pages_read_engagement`, `pages_manage_engagement`, `pages_read_user_content`.
   - **Generate Access Token** → sahifangizni tanlab ruxsat bering.
   - Tokenni `.env` dagi `FACEBOOK_USER_TOKEN=` qatoriga qo'ying.
3. Botni yangilang va sahifani ulang:
   ```powershell
   cd "D:\CRM AI Agent\agent"; docker compose --profile instagram up -d --build
   ```
   ```powershell
   cd "D:\CRM AI Agent\agent"; docker compose run --rm agent python -m bot.fb_token
   ```
   - `✓ Sahifa ulandi: ...` chiqishi kerak. Muddatsiz sahifa tokeni botning bazasiga saqlanadi.
   - Shundan keyin `.env` dagi `FACEBOOK_USER_TOKEN=` qatorini **bo'shating**.
   - Bir nechta sahifangiz bo'lsa, skript ro'yxatini chiqaradi. Keraklisining raqamini `FACEBOOK_PAGE_ID=` ga yozib, skriptni qayta ishga tushiring.
4. Ilovada **Messenger** (yoki **Webhooks**) → **Page** bo'limida:
   - Callback URL: `<TUNNEL>/facebook/webhook`
   - Verify token: o'sha `INSTAGRAM_VERIFY_TOKEN` qiymati
   - Fields: **messages**, **message_echoes**, **feed** ga obuna bo'ling.

## 4. Threads
1. Ilovada **Access the Threads API** → **Settings** bo'limida **Threads App secret** ni `THREADS_APP_SECRET=` qatoriga yozing.
2. **App roles → Roles → Threads Testers** ga Threads akkauntingizni qo'shing.
   - Keyin Threads ilovasida taklifni qabul qiling: **Sozlamalar → Akkaunt → Veb-sayt ruxsatlari → Takliflar**.
3. Ilovaning Threads bo'limidagi **User Token Generator** (yoki "Generate access token") orqali o'z akkauntingiz uchun token oling.
   - Kerakli ruxsatlar: `threads_basic`, `threads_content_publish`, `threads_read_replies`, `threads_manage_replies`.
   - Tokenni `THREADS_ACCESS_TOKEN=` qatoriga qo'ying.
   - Bot uni o'zi 60 kunlik tokenga almashtiradi va har hafta yangilab turadi.
4. Botni qayta ishga tushiring:
   ```powershell
   cd "D:\CRM AI Agent\agent"; docker compose --profile instagram up -d --build
   ```

---

## 5. Tekshirish
```powershell
cd "D:\CRM AI Agent\agent"; docker compose logs --tail 20 agent
```
Logda quyidagi yozuvlar bo'lishi kerak:
- `Instagram akkaunt: @...`
- `Facebook sahifa: ...`
- `Threads akkaunt: @...`

Keyin **boshqa** akkauntdan sinab ko'ring:
- Instagram Direct'ga yozing;
- Facebook sahifaga Messenger orqali yozing;
- postlarga kommentariya qoldiring.

Bot Threads'da birinchi ishga tushganda eski javoblarga javob bermaydi, faqat keyin yozilganlarga javob beradi.

## ⚠️ Bilib qo'ying
- **Sinov rejimi.** Ilova "Development" holatida faqat ilovada roli bor akkauntlar bilan ishlaydi (Testers). Sinov uchun ikkinchi akkauntingizni yoki xodimning akkauntini tester qilib qo'shing.
- **Haqiqiy mijozlar uchun** quyidagilar kerak:
  1. ilovani **Live** holatiga o'tkazish;
  2. **App Review** (Advanced Access);
  3. **Business Verification**.

  Bunga Privacy Policy havolasi va botning ishlashini ko'rsatuvchi qisqa video kerak bo'ladi. Meta bir necha kundan bir necha haftagacha tekshiradi.
- **Tunnel manzili** kompyuter qayta ishga tushganda o'zgaradi. Bot buni har daqiqada tekshiradi va Meta ilovasidagi
  Instagram/Facebook Callback URL'ini o'zi yangilaydi (`bot/meta_webhook.py`, `FACEBOOK_APP_ID` va
  `FACEBOOK_APP_SECRET` bilan). Logda «Meta webhook manzili yangilandi» chiqadi. Doimiy manzil uchun o'z domeningiz kerak.
- **24 soat qoidasi.** Instagram va Messenger'da bot mijozga faqat mijoz oxirgi marta yozganidan keyingi 24 soat ichida javob bera oladi.
- **Facebook'da mijoz ismi** ko'rinishi uchun Meta'dan "Business Asset User Profile Access" ruxsati kerak. Busiz mijoz CRM'da "Facebook mijoz" deb yoziladi.
