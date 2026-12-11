# AI agent: Telegram bot + Twenty CRM + Claude

## Lokal ASMO kassa

Kassa oynasida «Savdo», «Ombor», «Moliya», «Hisobotlar» va «Sozlamalar» bo‘limlari bor. Savdoda mahsulotlar va joriy chek yonma-yon turadi. Omborda mahsulot qatori ombor tafsilotlarini ochadi. Bo‘limlar orasida o‘tganda ochiq cheklar saqlanadi. **F2** savdo qidiruviga qaytaradi.

«Mijozni tanlash» orqali ism yoki telefon bilan qidiring yoki mijoz ma’lumotini shu chek uchun kiriting. Biriktirilgan mijoz ochiq va qoralama cheklarda saqlanadi. Naqd, karta yoki bo‘lib to‘lashdan keyin mijoz sotuv tarixida ko‘rinadi. Nasiyada mijozni biriktirish shart. **F6** naqd va qaytim oynasini ochadi, **F7** qolgan summani kartaga yozadi, **F8** bo‘lib to‘lashni ochadi, **F9** tayyor chekni tasdiqlaydi.

Ubuntu serverda kassa xizmatini ishga tushirish uchun `.env` fayliga kamida 16 belgili `POS_PASSWORD` yozing va `docker compose --profile pos up -d --build pos` buyrug‘ini bajaring. Standart manzil `http://127.0.0.1:8090`. Ikki kassa boshqa kompyuterdan ulanadigan bo‘lsa, xizmatni mahalliy HTTPS manzil orqali oching. Cloudflare tunnelini mavjud agentga yo‘naltirilgan holatda qoldiring.

Kassa va Mini App katalogi jonli qoldiqni bir xil `agent-data` bazasidan oladi. Ushbu versiyada ikkala xizmat bir Ubuntu hostidagi Compose loyihasida ishlaydi. Avval yangi mahsulot kiriting yoki eski mahsulot uchun `Ombor / QR` orqali kirim yozing.

**Internet yoki server uzilsa.** Server uyda, do'kon boshqa joyda bo'lgani uchun kassa oflayn ishlashga moslangan. Kassa sahifasi katalogni (narx va qoldiq bilan) brauzerda saqlaydi. Aloqa yo'qligida tepada qizil yozuv chiqadi, sotuv to'xtamaydi: chek navbatga yoziladi va aloqa tiklanishi bilan o'zi serverga yuboriladi (bir chek ikki marta yozilmaydi). Oflayn sotuv server tomonidan **rad etilmaydi**: haqiqiy sotilgan vaqti bilan yoziladi, narx o'zgargan yoki qoldiq yetmagan bo'lsa «ziddiyat» sifatida belgilanadi va kunlik hisobotda ko'rsatiladi (qoldiq manfiy bo'lmaydi, sanoq bilan to'g'rilanadi). Sahifa internetsiz qayta ochilishi uchun kassa HTTPS orqali ochilishi kerak (masalan `tailscale serve --bg --https=8443 http://127.0.0.1:8090`), shunda brauzer sahifani o'zida saqlab qo'yadi. Kassa kompyuteri va routerni UPS'ga ulang.

**Kassalar.** Boshida `Kassa 1` va `Kassa 2` bor. «Kassalar» tugmasi (faqat bosh parol `POS_PASSWORD` bilan kirganda) yangi kassa qo'shish, nomini o'zgartirish, o'chirish va har kassaga alohida parol berish imkonini beradi. Kassa paroli bilan kirgan kassir faqat o'z kassasidan sota oladi, kassa qo'sha olmaydi. Bosh parol admin uchun.

**Xodimlar.** Bosh parol bilan kirib «Xodimlar» oynasidan ism, login, kassa, kamida 6 belgili PIN yoki parol, maksimal chegirma foizi va qaytarish ruxsatini belgilang. Kassir kirishda o‘z kassasi, login va PIN’ini yozadi. Birinchi xodim biriktirilgach shu kassa xodim hisobi yoki bosh parol bilan ochiladi. Kassirning chegirma limiti qator va butun chek chegirmalarining yig‘indisiga qo‘llanadi. Chek, qaytarish, smena va bekor qilingan chek yozuvlarida xodim saqlanadi. Xodim hisobi bilan kirish va yangi sotuv uchun kassa serveriga ulanish kerak. Aloqa tasdiqlash paytida uzilsa, aynan o‘sha sotuv kassirning navbatida qoladi.

**Kirim tannarxi.** Kirimda (va yangi mahsulotda) «Tannarx» maydoniga bir donaning kelish narxini yozing. Tizim o'rtacha tannarxni hisoblaydi va hisobotda foydani ko'rsatadi. Tannarx yozilmagan tovarlar foydaga qo'shilmaydi, hisobotda alohida ko'rsatiladi.

Kassada qabul qilingan summalarni Click, Payme, Plastik karta va Naqd maydonlarida taqsimlang. Yig‘indi savatga teng bo‘lganda «To‘landi» tugmasi ochiladi. Server sotuvni saqlagach, ichki savdo cheki brauzerda chop etishga ochiladi. To‘lovlar terminal yoki provayderda bajariladi va bu oynaga kassir tomonidan qayd etiladi. Fiskal chek uchun fiskal qurilma yoki xizmat alohida integratsiya qilinadi.

Sotuvlar tarixida kassani tanlab, saqlangan chekni ochish va qayta chiqarish mumkin. Tovar qaytarilganda miqdorni va qaytarilgan to‘lov usullarini yozing. Sotishga yaroqli tovar uchun «Omborga» katagini belgilang.

«Ombor / QR» ichida fakt qoldig‘ini sanab kiritish, sababini yozish va ombor harakatlarini ko‘rish mumkin. Sanoq vaqtida kirim, sotuv yoki qaytarish bo‘lsa, tizim qoldiqni qayta tekshirishni so‘raydi. «Minimal sotuv qoldig‘i» berilgan mahsulotlarda ro‘yxat orqali kam qolganlarni ko‘ring.

**Ombor hujjatlari.** «Ombor → Inventarizatsiya»da bir nechta mahsulot uchun sanoq, hisobdan chiqim yoki tannarxni qayta baholash hujjati ochiladi. «Ta’minotchilar»da kirim va qaytarish qoralama bo‘lib saqlanadi. Ro‘yxatdan «Tasdiqlash» bosilganda hujjatning barcha qatorlari birgalikda qo‘llanadi. Sanoqda bo‘sh fakt maydoni sanalmaganini, `0` esa tovar topilmaganini bildiradi. Tasdiqlangan sanoq, chiqim va qayta baholash hujjatlarini CSV formatida yuklash mumkin.

Mahsulot tafsilotlarida ombor tarixini sana va amal turi bo‘yicha filtrlash mumkin. «Hisobotlar → Tahlil → Sana bo‘yicha qoldiq» saqlangan tarixiy narx va tannarxdan foydalanadi. Tannarx yozuvi mavjud bo‘lmagan eski sanalarda hisobot yetishmayotgan ma’lumotni ko‘rsatadi. Ombor ro‘yxatida mahsulotlarni belgilab toifasini birgalikda yangilash mumkin. Narx yorlig‘i o‘lchami va tarkibidan tuzilgan andozalar shu brauzerda kassa bo‘yicha saqlanadi.

«Hisobot» har kassadagi va barcha kassalardagi jami sotuv, qaytarish va sof tushumni to‘lov usuli bo‘yicha ko‘rsatadi. Sana Toshkent vaqti bilan server tasdiqlagan vaqtga asoslanadi. Sanasi yo‘q eski cheklar sotuvlar tarixida saqlanadi.

### Kunlik hisobot (Excel + PDF)

Har kuni `HISOBOT_VAQT` da (standart `22:00`, Toshkent vaqti) bot `HISOBOT_IDLAR` dagi Telegram ID'larga (vergul bilan bir nechta) o'sha kunning Excel va PDF hisobotini yuboradi: jami savdo, kassalar va to'lov usullari bo'yicha, foyda, sotilgan tovarlar, kirimlar (tannarx bilan), sanoqlar, Telegram buyurtmalari, admin o'zgarishlari, oflayn ziddiyatlar va kam qolgan tovarlar. Server o'chib qolib vaqt o'tib ketgan bo'lsa, yonganidan keyin yuboradi. Istalgan kun hisobotini fayl qilib olish: `docker compose exec agent python -m bot.kunlik 2026-12-07` (fayllar baza yonida, `/data/kunlik-2026-12-07.xlsx` va `.pdf` bo‘lib yoziladi). ID'ni bilish uchun botga @userinfobot orqali o'z ID'ingizni oling va `.env` ga yozing:

```
HISOBOT_IDLAR=123456789,987654321
HISOBOT_VAQT=22:00
```

### Kommentariyada qoldiq

Postga mahsulot raqamini yozing: `№041`, `№042` (yoki `#41`). Bitta videoda 5 ta mahsulot bo'lsa, 5 ta raqamni yozing. O'lchamlari har xil bo'lsa (masalan archa 1.5 m va 1.8 m), har o'lcham katalogda alohida mahsulot va alohida raqam bo'lsin. Kimdir kommentariyada «bormi?» desa, AI shu raqamlardagi qoldiqni aytadi («4 dona qoldi» / «tugagan»), **narxini kommentariyada aytmaydi**, narxni direktga yo'naltiradi.

### BTS narxini sozlash

Kassadagi «BTS narxi» savatdagi tovar vazni, qadoq va kiritilgan hajmiy vazn asosida sozlangan tarifni tanlaydi. Tarif fayli bazaning yonida `bts-tariffs.json` nomi bilan turadi. Compose ichida standart manzil `/data/bts-tariffs.json`. Mahalliy Windows sinovida u `data/local-demo/bts-tariffs.json` bo‘ladi. Quyidagi shakldagi narx va vazn faqat misol. Ishlatishdan oldin o‘zingiz tasdiqlagan BTS tariflarini kiriting.

```json
{
  "origin": "1027",
  "points": [{"code": "1003", "name": "OLMALIQ", "address": "Furqat ko‘chasi, 3-30"}],
  "rates": [{"origin": "1027", "destination": "1003", "up_to_g": 1000, "price": 20000}]
}
```

BTS narxi hisobi uchun har mahsulotning vazni grammlarda saqlangan bo‘lishi kerak. Tizim vaznga mos tarif topa olmasa, operatorga xabar beradi. «BTS narxi» hisob-kitob oynasi orqali jo‘natma rasmiylashtirilmaydi. [BTS punktlari](https://bts.uz/uz/nashi-ofisi) · [Tarif kartalari](https://bts.uz/uz/dokumenty)

Telegram buyurtmasida ombor qoldig‘i yuritiladigan tovar `SHOP_HOLD_MINUTES` daqiqaga (standart 60) band bo‘ladi. Band faol bo‘lsa, ikki kassa ham shu tovarni sotuvga ochiq qoldiqdan chiqarib hisoblaydi. Mini App admin panelidagi `Bekor qilindi` bandni bo‘shatadi, `Topshirildi` ombor chiqimini yozadi. Muddati o‘tgan band avtomatik bo‘shaydi.

## Nima qiladi
- **Mijozlarga javob beradi:** botga yozilgan xabarlarga, Telegram Business ulangan bo'lsa shaxsiy akkauntga kelgan xabarlarga ham.
- **CRM'ga yozadi:** mijoz kartasi, bog'cha/tashkilot va "Yangi so'rov" bosqichidagi buyurtma.
- **Xodimga o'tkazadi:** noma'lum narx, chegirma, to'lov, shikoyat bo'lsa. Shu mijozga bot 6 soat jim turadi.
- **Xodimlar guruhi:** bot bildirishnomalarni shu guruhga yuboradi. Bildirishnomaga **reply** qilib yozsangiz, javob mijozga boradi.
- **Kanal kommentariyalari:** kanal postiga yozilgan kommentariyaga qisqa javob beradi.
- **Haftalik hisobot:** har dushanba 09:00 da xodimlar guruhiga yuboriladi.
- **Bilim bazasi:** `bilim/` papkasidagi fayllar. O'zgartirsangiz, bot qayta ishga tushirmasdan yangi ma'lumotni ishlatadi.
- **Narxi kiritilmagan mahsulot:** AI rasmini yuboradi, narxni o'ylab topmaydi, "narxini menejer aytadi" deydi. Shu paytning o'zida xodimlar guruhiga "🙋 Xodim kerak (NARX_NOMALUM)" xabari ketadi.

## Ilovada ro'yxatdan o'tish
- Ilovani birinchi marta ochgan mijoz avval ro'yxatdan o'tadi: ism, familiya, telefon, keyin **viloyat → shahar/tuman → mahalla** ro'yxatdan tanlanadi. Ro'yxatdan o'tmagan buyurtma bera olmaydi.
- Ma'lumot bot bazasiga (`users` jadvali) va CRM'dagi mijoz kartasiga yoziladi: manzil kartaning **City** maydonida. Yangi mijoz haqida xodimlar guruhiga xabar keladi. Buyurtmalarda ham manzil ko'rsatiladi.
- Hududlar ro'yxati: `web/hudud.json` (14 viloyat, 205 shahar/tuman, 9 458 mahalla, lotin va kirill). Manba: [pdlpad/SOATO](https://github.com/pdlpad/SOATO), litsenziya CC BY 4.0. Lotincha nomlar kirilldan avtomatik o'girilgan. Yangilash: `setup/hudud_qur.py` boshidagi buyruq.

## Server (2026-12-04 dan)
Hamma narsa uy serverida ishlaydi, kompyuterni yoqib qo'yish shart emas.

| Nima | Qayerda |
|---|---|
| Server | Ubuntu 26.04, lokal IP `192.168.100.12`, foydalanuvchi `asmo` (kirish faqat SSH kalit bilan) |
| CRM (Twenty) | **https://asmo.taild1b9bb.ts.net**, faqat Tailscale o'rnatilgan qurilmalardan ochiladi |
| Bot va ilova | `~/asmo/agent` (shu papkadagi kod) |
| Twenty | `~/asmo/twenty` |
| Zaxiralar | `/backup/crm` (500GB HDD), `~/asmo/backups` shu papkaga havola |
| Xavfsizlik hisoboti | `D:\CRM AI Agent\XAVFSIZLIK_HISOBOTI.md` |

- **Serverga kirish (shu kompyuterdan):** `ssh asmo@192.168.100.12`.
- **Svet o'chib yonsa:** server o'zi yonadi va hamma xizmatlar o'zi ishga tushadi. CRM 2–3 daqiqada ochiladi.
- **Kodni o'zgartirgandan keyin:** asl kod `D:\CRM AI Agent\agent` da turadi. O'zgartirilgan fayllarni serverga ko'chirib, qayta build qilinadi:
  ```powershell
  cd "D:\CRM AI Agent"; tar --exclude=__pycache__ -cf - agent/bot agent/web agent/Dockerfile agent/requirements.txt agent/README.md | ssh asmo@192.168.100.12 "cd ~/asmo && tar -xf - && cd agent && docker compose up -d --build agent"
  ```
  Ko'chirishdan oldin bazaning zaxirasini oling (zaxiralar `~/asmo/zaxira/` da):
  ```powershell
  ssh asmo@192.168.100.12 'cd ~/asmo/agent && docker run --rm --volumes-from $(docker compose ps -q agent) -v ~/asmo/zaxira:/z alpine cp /data/agent.db /z/agent-$(date +%Y%m%d-%H%M).db'
  ```
- **Bot tokeni o'zgarsa:** yangi tokenni serverdagi `~/asmo/agent/.env` ning `TELEGRAM_BOT_TOKEN=` qatoriga yozing (`nano ~/asmo/agent/.env`), keyin `cd ~/asmo/agent && docker compose up -d agent`. Bot havolasini (`t.me/...`) hech qayerga yozish shart emas: bot o'z nomini tokendan oladi, «🛍 Do'kon» tugmasini o'zi o'rnatadi. Yangi botni xodimlar guruhiga va kommentariya guruhiga admin qilib qo'shing, BotFather'da Group Privacy'ni o'chiring, Telegram Business'da qayta ulang. Adminlar bazada saqlangani uchun o'chib ketmaydi.
- **Kompyuterdagi eski nusxa:** `D:\CRM AI Agent` dagi Docker konteynerlari to'xtatilgan va o'zi yonmaydi. Ular faqat zaxira sifatida turibdi. Ikkalasini birga yoqmang, aks holda ikkita bot bir-biriga xalal beradi.

### CRM'ga kirish (Tailscale)
CRM internetga ham, lokal tarmoqqa ham ochiq emas. U faqat Tailscale tarmog'idagi qurilmalardan, shifrlangan HTTPS orqali ochiladi.
1. Qurilmaga Tailscale o'rnating: kompyuterga https://tailscale.com/download, telefonga App Store yoki Play Market'dan.
2. Do'konning Tailscale hisobi bilan kiring. Yangi xodimni https://login.tailscale.com/admin/users → **Invite users** orqali taklif qiling.
3. Brauzerda https://asmo.taild1b9bb.ts.net ni oching.

Bot CRM'ga server ichidan ulanadi, Tailscale unga ta'sir qilmaydi.

## Ishga tushirish (bir martalik, tarix uchun)

### 1. Telegram bot yaratish
1. Telegram'da **@BotFather** ga yozing va `/newbot` buyrug'ini bering. Botga nom va username bering (masalan `AsmoBot`).
2. BotFather bergan tokenni `agent/.env` fayliga, `TELEGRAM_BOT_TOKEN=` dan keyin qo'ying.
3. Kanal kommentariyalariga javob berishi kerak bo'lsa: BotFather → `/mybots` → bot → Bot Settings → **Group Privacy → Turn off**.

### 2. AI kaliti

**Bepul sinov uchun: Google Gemini** (`AI_PROVIDER=gemini`)
1. https://aistudio.google.com/apikey saytiga Google akkaunt bilan kiring va **Create API key** ni bosing.
2. Kalitni `agent/.env` fayliga, `GEMINI_API_KEY=` dan keyin qo'ying.
3. Bepul tarifda kunlik so'rovlar soni cheklangan. Google bepul tarifdagi suhbatlarni o'z modellarini yaxshilash uchun ishlatishi mumkin, shuning uchun mijozlarning maxfiy ma'lumotlarini yozdirmang.

**Keyinchalik, sifatliroq variant: Claude** (`AI_PROVIDER=claude`)
1. https://console.anthropic.com saytiga kiring → **API Keys** → Create Key.
2. Billing bo'limida balans to'ldiring.
3. Kalitni `ANTHROPIC_API_KEY=` dan keyin qo'ying.

Qaysi AI ishlatilishini `.env` dagi `AI_PROVIDER` qatori hal qiladi. O'zgartirgandan keyin `docker compose up -d` buyrug'ini qayta bering.

### 3. Xodimlar guruhi
1. Telegram'da xodimlar uchun guruh oching va botni guruhga qo'shing.
2. Guruhda `/chat_id` deb yozing. Bot raqam qaytaradi, masalan `-1001234567890`.
3. Shu raqamni `STAFF_CHAT_ID=` dan keyin yozing.

### 4. (Ixtiyoriy) Kanal kommentariyalari
1. Botni kanalning **muhokama guruhiga** qo'shing.
2. O'sha guruhda `/chat_id` deb yozing va chiqqan raqamni `COMMENTS_GROUP_ID=` ga yozing.

### 5. (Ixtiyoriy) Telegram Business
Bu bosqich shaxsiy akkauntingizga kelgan xabarlarga bot javob berishi uchun kerak. Telegram Premium talab qilinadi.
1. Telegram → Sozlamalar → **Telegram Business** → **Chatbots** bo'limiga kiring.
2. Botning username'ini kiriting va unga javob berishga ruxsat bering.
3. Siz chatga o'zingiz yozsangiz, bot shu mijozga 6 soat jim turadi.

### 6. Ishga tushirish
Twenty ishlab turgan bo'lishi kerak. Keyin serverda:
```bash
cd ~/asmo/agent
docker compose up -d --build
docker compose logs -f
```

## Xodimlar guruhidagi buyruqlar
| Buyruq | Nima qiladi |
|---|---|
| `/hisobot` | O'tgan hafta hisoboti |
| `/hisobot joriy` | Shu hafta (dushanbadan bugungacha) |
| bildirishnomaga reply qilib matn yozish | Javob mijozga yuboriladi |
| bildirishnomaga reply qilib `/bot_yoq` | Bot shu mijozga yana javob beradi |

## Telegram ilova-do'kon (Mini App)
Botda pastki chap burchakda **🛍 Do'kon** tugmasi bor. `/start` va `/dokon` buyruqlari ham do'konni ochadigan tugma beradi.

- **Mijoz nima qila oladi:** katalogni bo'limlar bo'yicha ko'radi, qidiradi, mahsulot rasmini kattalashtiradi, savatchaga soladi. Keyin ism, telefon va olish usulini (do'kondan yoki pochta) yozib buyurtma beradi.
- **Buyurtmadan keyin:**
  - CRM'da mijoz kartasi va "Yangi so'rov" bosqichida buyurtma ochiladi, summa va xizmat turi bilan.
  - Xodimlar guruhiga "🛍 Ilovadan buyurtma" xabari keladi. Unga reply qilib yozilgan javob mijozga boradi.
  - Mijozga botda tasdiq xabari keladi.
- **Mahsulotlar** xuddi shu katalogdan olinadi (xodimlar guruhiga rasm + narx). Bo'limni AI tanlaydi, `/kategoriya 12 O'yinchoqlar` bilan o'zgartiriladi.
- **Bo'limlar:** Bog'cha hujjatlari, O'yinchoqlar, Stol o'yinlari, Konstruktor va pazllar, Bezaklar, Kanselyariya, Boshqa. Ilovada faqat mahsuloti bor bo'limlar ko'rinadi.
- **Xavfsizlik:**
  - buyurtma faqat Telegram imzosi bilan qabul qilinadi, narxlar serverda qayta hisoblanadi;
  - bitta foydalanuvchi 10 daqiqada ko'pi bilan 5 ta buyurtma bera oladi;
  - sahifalarda faqat o'zimizning kod va Telegram SDK ishlaydi (CSP).
  - `web/*.html` dagi `<script>` ni o'zgartirsangiz, CSP hash'i bot qayta ishga tushganda o'zi yangilanadi. Faqat `onclick=` kabi inline handler yozmang, CSP ularni bloklaydi.
- **Manzil:** ilova bepul Cloudflare tunnel orqali ishlaydi. Har safar qayta ishga tushganda manzil o'zgaradi, bot menyu tugmasini o'zi yangilaydi. Doimiy domen olinsa, `.env` ga `SHOP_URL=https://domen.uz` yoziladi.

## Admin panel
Botga shaxsiy chatda `/admin` deb yozilsa, panel ochiladigan tugma chiqadi. Panel faqat adminlarga ochiladi. Admin Telegram user ID bo'yicha aniqlanadi va har so'rovda Telegram imzosi tekshiriladi.

- **Birinchi admin:** xodimlar guruhining egasi yoki guruh admini guruhda `/admin` deb yozadi. Yana bir yo'l: `.env` dagi `ADMIN_IDS=123,456` qatori.
- **Keyingi adminlar:** odam botga `/id` yozib, ID raqamini oladi. Mavjud admin uni panelning «Adminlar» bo'limiga kiritadi.

| Bo'lim | Nima qilinadi |
|---|---|
| 📦 Mahsulot | Telefondan rasm olib yangi mahsulot qo'shish. Nom, narx, bo'lim, izoh, AI tavsifini o'zgartirish. Rasmni burish (↺ ↻), almashtirish, olib tashlash |
| 🧾 Buyurtma | CRM'dagi buyurtmalar: mijoz, telefon, summa, to'langan, qoldiq. Bosqichni o'zgartirish |
| 📊 Hisobot | O'tgan hafta yoki shu hafta hisoboti |
| 📝 Ma'lumot | Bot bilim bazasi (do'kon ma'lumotlari, narxlar, savol-javob, uslub). Saqlansa, bot darhol yangisini ishlatadi |
| 👥 Adminlar | Admin qo'shish va o'chirish |

## Mahsulot rasmlari
Rasm **yuklanganidek** saqlanadi. Faqat telefon EXIF'i bo'yicha to'g'rilanadi va hajmi kichraytiriladi (1600 px). Fon olib tashlash, logo qo'yish va avtomatik burish yo'q: serverning kuchi bunga yetmaydi.

Tayyor rasmni (oq fon, logo) o'zingiz tayyorlaysiz, masalan GPT Image bilan, va admin paneldan yuklaysiz. Kerak bo'lsa panelda ↺ ↻ bilan qo'lda burasiz. Asl yuklangan rasm `/data/katalog/asl/` da saqlanadi.

## Mahsulotlar katalogi (rasm + narx)
Bot xodimlar guruhidagi rasmlarni ko'rishi uchun uni guruhda **admin** qiling (Group Privacy yoqilgan bo'lsa, oddiy a'zo bot rasmlarni ko'rmaydi).

1. Xodimlar guruhiga mahsulot rasmini yuboring va izohiga (caption) nomi va narxini yozing: `Qorbobo katta rasm - 25000`.
   - Ikkinchi qatordan qo'shimcha ma'lumot yozsa bo'ladi: o'lcham, rang, nechta dona.
   - Narx kelishiladigan bo'lsa: `Bog'cha to'liq bezagi - kelishiladi`.
   - Shu nom bilan qayta yuborilsa, rasm va narx yangilanadi.
   - Har bir rasmni alohida xabarda yuboring (albom qilib emas).
2. Bot `✅ Katalogga qo'shildi: #12 ...` deb javob beradi.
   Keyin AI rasmga qarab mahsulot tavsifini yozadi, masalan "yog'och soat, rangli raqamli shakllar, pingvin rasmi". Tavsif noto'g'ri bo'lsa, `/tavsif 12 to'g'ri tavsif` bilan tuzatiladi.
3. Mijoz shu mahsulotni so'rasa, bot rasmini nomi va narxi bilan yuboradi. Instagram va Facebook'da rasm o'rniga nomi va narxi matn bilan boradi.
4. Mijoz mahsulot nomini bilmasa ham bo'ladi. U ta'riflab yozsa ("pingvinli soat") yoki rasm yuborsa, AI tavsiflar bilan solishtirib qaysi mahsulot ekanini topadi. Bu hozircha Telegram'da ishlaydi.

### Ko'p rasmni birdan kiritish (papkadan)
Tayyor rasmlar `Desktop\Tayyor tovar rasmlari` papkasida turadi, fayl nomi `01 - Nom.jpg` ko'rinishida. Fayl nomidagi raqam olib tashlanib, qolgani mahsulot nomi bo'ladi. Mahsulot narxsiz qo'shiladi, AI har biriga tavsif yozadi va bo'lim tanlaydi.
- Shu nomli mahsulot katalogda bo'lsa, u o'tkazib yuboriladi. Shuning uchun papkani qayta yuklash xavfsiz.
- Ikkita fayl nomi raqamsiz bir xil bo'lib qolsa (`... 2.jpg`, `... 3.jpg`), nomini oldindan farqlang, masalan `(1-to'plam)`.
- Katalogdan o'chirilgan mahsulotning fayli papkada qolsa, keyingi yuklashda u qaytib keladi. Bunday faylni papkadan oling yoki faqat yangi fayllarni yuklang.

Faqat yangi fayllarni serverga ko'chirib yuklash (misol: 116-dan boshlab):
```powershell
cd "$env:USERPROFILE\Desktop\Tayyor tovar rasmlari"
ssh asmo@192.168.100.12 "mkdir -p ~/import-yangi"
scp (Get-ChildItem | Where-Object { [int]($_.Name -split ' ')[0] -ge 116 }).FullName asmo@192.168.100.12:import-yangi/
ssh asmo@192.168.100.12 "cd ~/asmo/agent && docker compose run --rm -v ~/import-yangi:/import:ro agent python -m bot.katalog_qosh --papka /import && rm -rf ~/import-yangi"
```

### Narxlarni ro'yxat bilan kiritish
1. Ro'yxat chiqarish (id; nom; bo'lim; narx):
   ```powershell
   ssh asmo@192.168.100.12 "cd ~/asmo/agent && docker compose exec -T agent python -m bot.katalog_qosh --royxat /data/narxlar.csv && docker compose exec -T agent cat /data/narxlar.csv" > "D:\CRM AI Agent\narxlar.csv"
   ```
2. `narxlar.csv` ni Excel'da oching va `narx` ustuniga so'mda yozing. Bo'sh qoldirilgan narx "kelishiladi" bo'ladi. `nom` ustunida nomni ham tuzatsa bo'ladi.
3. Katalogga yozish:
   ```powershell
   Get-Content "D:\CRM AI Agent\narxlar.csv" -Raw | ssh asmo@192.168.100.12 "cd ~/asmo/agent && docker compose exec -T agent sh -c 'cat > /data/narxlar.csv && python -m bot.katalog_qosh --narx /data/narxlar.csv'"
   ```

| Buyruq | Nima qiladi |
|---|---|
| `/katalog` | Katalogdagi hamma mahsulotlar ro'yxati |
| `/katalog qorbobo` | Katalogdan qidirish |
| `/mahsulot 12` | 12-mahsulot rasmini ko'rish |
| `/narx 12 30000` | Narxni o'zgartirish |
| `/nom 12 Yangi nom` | Nomini o'zgartirish |
| `/tavsif 12 matn` | AI tavsifini tuzatish |
| `/ochir 12` | Katalogdan olib tashlash |

Sinov (AI'siz): `docker compose run --rm agent python -m bot.katalog_test`. AI bilan sinash uchun oxiriga `--ai` qo'shing.

## Foydali buyruqlar
Quyidagi buyruqlar serverda, `~/asmo/agent` papkasida bajariladi (`ssh asmo@192.168.100.12`, keyin `cd ~/asmo/agent`).
```powershell
docker compose run --rm agent python -m bot.selftest
```
Bu buyruq AI'siz sinov qiladi: CRM'ga yozish va hisobotni tekshiradi.

```powershell
docker compose run --rm agent python -m bot.selftest --ai
```
Bu buyruq AI bilan Telegram'siz sinov suhbati o'tkazadi. Uchta mijoz xabari yuboriladi, natijada CRM'ga nima yozilgani ko'rsatiladi, keyin sinov yozuvlari savatga o'tkaziladi.

```powershell
docker compose run --rm agent python -m bot.report 2026-11-23 2026-11-29
```
Bu buyruq tanlangan sanalar uchun hisobotni ekranga chiqaradi.

## Sozlamalar (`.env`)
- `CLAUDE_MODEL=claude-opus-5-5`: eng kuchli model.
  - Arzonroq variant `claude-sonnet-5-5`, eng arzoni `claude-haiku-5-5`.
- `CLAUDE_EFFORT=low`: chat uchun tez va arzon. Murakkabroq javoblar kerak bo'lsa `medium` qiling.
- Rad javobi bo'lsa (refusal), so'rov avtomatik zaxira modelga o'tadi (`fallbacks: "default"`).

## Xavfsizlik
- Agent faqat yaratadi va yangilaydi: o'chirmaydi, narx va to'lovni o'zgartirmaydi.
- Kalitlar faqat `.env` faylida turadi (serverda `chmod 600`). Bu faylni hech kimga yubormang.
- Twenty serverda faqat `127.0.0.1:3000` da tinglaydi va tashqariga faqat Tailscale HTTPS orqali chiqadi (`tailscale serve`). Agent unga Docker ichki tarmog'i orqali ulanadi.
- Internetga faqat ilova va webhook'lar ochiq (Cloudflare tunnel). Admin API va buyurtmalar Telegram imzosisiz rad etiladi, Facebook va Instagram webhook'lari imzo bilan tekshiriladi.
- Server: SSH faqat kalit bilan va faqat `asmo` uchun, fail2ban, ufw, avtomatik xavfsizlik yangilanishlari (kerak bo'lsa 04:00 da qayta yuklanadi). Sozlamalar skripti: `setup/server-xavfsizlik.sh`, Tailscale: `setup/tailscale-ornatish.sh`.
- To'liq audit va ochiq qolgan masalalar: `D:\CRM AI Agent\XAVFSIZLIK_HISOBOTI.md`.
