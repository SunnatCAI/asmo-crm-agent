# YesPOS: «MXIK kiritish» videosi tahlili va ASMO POS bilan solishtirish

**Video:** `Mxik Kiritsh(1).mp4`, 2:51, 1920×1080. Ekran yozuvi, ovozli tushuntirish bilan.
**Mavzu:** tovar kartasiga MXIK (ИКПУ) kodini va MXIK o'lchov birligini kiritish. Kod soliq qo'mitasining
milliy katalogidan (tasnif.soliq.uz) shtrix-kod orqali topiladi.

Kadrlar: `ekranlar/` (to'liq o'lcham), `varaq/` (har 3 soniyadagi kadrlar, vaqt belgisi bilan).
Ovoz matni: `transkript.txt` (Whisper, o'zbek tili; ba'zi so'zlar noaniq tanilgan bo'lishi mumkin).

---

## 1-bosqich. Videodagi oynalar

Videoda 5 ta oyna bor: 4 tasi YesPOS ichida, 1 tasi tashqi sayt.

### 1. Bosh oyna: «Hisobotlar» menyusi (0:00–0:17)

![Bosh oyna](ekranlar/01_001s.jpg)

- **Vazifasi:** dastur kirish nuqtasi. Chap panelda bo'limlar, o'ngda tanlangan bo'limning plitkalari.
- **Chap panel (yuqoridan pastga):** logotip; filial tanlagich («YesPos 1-filial / Chilonzor», ochiladigan ro'yxat);
  Hisobotlar, Tovarlar, Ombor, Moliya, Xodimlar, Mijozlar, Sozlamalar; versiya (v1.0.1.99); panelni yig'ish tugmasi (‹);
  pastda «Balans: 44 800 000 UZS», «Malumotlarim» va til tugmasi (globus).
- **Yuqorida:** ochiq oynalar yorliqlari (tab). Bu yerda «… menyusi».
- **Hisobotlar plitkalari:** Sotuvlar hisoboti, Cheklar, Smena, Inventarizatsiyani baholash, Sotuvlar tarixi,
  Naqd tranzaktsiyalar, Saldo.
- **Keyingi qadam:** chap paneldagi «Tovarlar».

### 2. «Tovarlar menyusi» (0:18–0:25)

![Tovarlar menyusi](ekranlar/02_022s.jpg)

- **Vazifasi:** tovarlar bilan ishlash bo'limlarini tanlash.
- **Plitkalar:** Tovarlar, Kategoriyalar, Kiloli tovarlar, Narx teglarini chop etish, Seriyali tovarlar.
- **Keyingi qadam:** «Tovarlar» plitkasi yangi «Tovarlar» yorlig'ini ochadi.

### 3. «Tovarlar» ro'yxati (0:26–0:44, 2:42–2:51)

![Tovarlar ro'yxati](ekranlar/03_028s.jpg)
![Shtrix-kod bo'yicha qidiruv](ekranlar/05_043s.jpg)

- **Vazifasi:** barcha tovarlar jadvali, qidirish va tovar kartasini ochish.
- **Yuqori qator:** «Qidirish…» maydoni (nom, artikul yoki shtrix-kod; ✕ bilan tozalanadi), narx turi / filial tanlagichi
  («Yespos 1-filial»), «Toifa» (filtr), «Yaratish» (yangi tovar).
- **Asboblar qatori (o'ngda):** qo'ng'iroqcha (bildirishnoma), «…» (amallar menyusi), «Ko'rsatish / Yashirish» (ustunlar).
- **Jadval ustunlari:** №; har qatorda 3 belgi: ⓘ ma'lumot, $ narx, ↺ tarix; belgilash katakchasi; Artikul; Nomi;
  Tannarxi; Marja (+20%, yashil); Narxi; Qoldiq; Min.qoldiq; holat nuqtasi (yashil bor, qizil tugagan); O'lchov…
- **Pastda:** sahifadagi qatorlar soni (100000), sahifalash (‹ 1 ›).
- **Ish oqimi:** qidiruvga shtrix-kod `4780101732104` yoziladi (skaner bilan ham bo'ladi), jadvalda bitta tovar qoladi,
  **tovar nomi bosilsa** tovar kartasi yangi yorliqda ochiladi.

### 4. Tovar kartasi «Tov.: Ays teas 1.25L» (0:44–1:06, 2:10–2:41)

![Tovar kartasi, yuqori qismi](ekranlar/06_044s.jpg)
![MXIK to'ldirilgan holat](ekranlar/08_052s.jpg)
![MXIK bo'sh holat](ekranlar/09_061s.jpg)

- **Vazifasi:** tovarning barcha ma'lumotlarini tahrirlash. Alohida yorliqda ochiladi (sarlavha «Tov.: <nomi>»).
- **Maydonlar tartibi (yuqoridan):**
  1. Artikul (10395)
  2. Nomi
  3. Toifa (ochiladigan ro'yxat)
  4. Asosiy yetkazib beruvchi (ochiladigan ro'yxat)
  5. Katakchalar: Seriyali; Onlayn do'konga tegishli; Soliq solinadi (QQS); Markirovkali
  6. Barkod: bir nechta shtrix-kod «chip» ko'rinishida, har birida ✕; «Type and press enter» bilan yangisi qo'shiladi; o'ngda hammasini tozalash ✕
  7. O'lchov (Dona, ro'yxat) | Og'irligi
  8. Min.qoldiq | 1 blokda
  9. Narx turi (filial, ro'yxat) | Narxi | Valyuta (UZS)
  10. **MXIK** | **MXIK O'lchov birligi** (ro'yxat, MXIK kiritilgandan keyin chiqadi)
  11. Komitet
  12. «Qo'shimcha malumotlar» (yig'iladigan bo'lim)
  13. Pastda: **O'chirish** (qizil, chapda) va **Saqlash** (ko'k, o'ngda)
- **Muhim xatti-harakat:** MXIK maydoni bo'shatilsa «MXIK O'lchov birligi» yo'qoladi, «Komitet» MXIK yoniga suriladi
  (1:00 dagi kadr). Kod qo'yilgach birlik ro'yxati yana chiqadi va tanlanadi (2:21–2:36).
- **Ish oqimi:** MXIK bo'sh, kerakli kod katalogdan olinadi, maydonga qo'yiladi, birlik tanlanadi, «Saqlash» bosiladi,
  dastur «Tovarlar» ro'yxatiga qaytadi.

### 5. Tashqi sayt: milliy katalog tasnif.soliq.uz (1:06–2:09)

![Katalog bosh sahifasi](ekranlar/11_082s.jpg)
![Shtrix-kod bo'yicha qidiruv natijasi](ekranlar/16_125s.jpg)

- **Vazifasi:** shtrix-kod bo'yicha rasmiy MXIK kodini topish. Bu YesPOS'ning qismi emas: brauzerda yangi yorliq ochiladi.
- **Qidiruv turlari (radio):** matn bo'yicha kengaytirilgan, matn bo'yicha (standart), ИКПУ bo'yicha, shtrix-kod bo'yicha,
  ТН ВЭД kodi bo'yicha, brend bo'yicha va boshqalar.
- **Ish oqimi:** qidiruvga shtrix-kod yoziladi. «Найдено совпадений: 0», lekin «Возможно вы искали: 1» tugmasi chiqadi,
  u bosiladi. Natija kartasida: **Код ИКПУ 02202002004024061**, nomi, guruh, **o'lchov birligi «шт (пэт бутылка) 1,25 литр»**,
  sinf daraxti (guruh → sinf → pozitsiya → subpozitsiya → brend → atribut), markirovka: yo'q, shtrix-kod.
  Kod sichqoncha bilan belgilanib nusxalanadi (Ctrl+C), YesPOS'ga qaytiladi.

### Qisqa tugmalar (hotkey)

Videoda maxsus qisqa tugma ko'rsatilmadi. Ishlatilgani: nusxalash/qo'yish (Ctrl+C / Ctrl+V), qidiruvda Enter,
barkod maydonida Enter (yangi kod qo'shish).

### Videodagi to'liq ish oqimi

```
Bosh oyna → Tovarlar → Tovarlar plitkasi → qidiruvga shtrix-kod → tovar nomini bosish
→ Tovar kartasi (MXIK bo'sh) → brauzerda tasnif.soliq.uz → shtrix-kod bilan qidirish
→ «Возможно вы искали» → ИКПУ kodini nusxalash → kartaga qaytish → MXIK maydoniga qo'yish
→ MXIK o'lchov birligini tanlash → Saqlash → Tovarlar ro'yxati
```

### Ovozda nima tushuntirildi

To'liq matn `transkript.txt` da (avtomatik tanish, so'zlar buzilgan; mazmuni quyidagicha):

| Vaqt | Oyna | Tushuntirilgan gap |
|---|---|---|
| 0:00–0:10 | Bosh oyna | Mavzu: tovarning MXIK (ИКПУ) kodini tasnif.soliq.uz saytidan topib qo'yish. |
| 0:10–0:17 | Bosh oyna | app.yespos.uz saytiga o'z ID, login va parol bilan kiriladi. |
| 0:18–0:25 | Tovarlar menyusi | Chap paneldagi «Tovarlar» bo'limi, keyin «Tovarlar» plitkasi. |
| 0:25–0:43 | Tovarlar ro'yxati | Qidiruv tugmasi bosiladi, tovar shtrix-kodi skaner bilan o'qitiladi, topilgan tovarning nomi bosiladi. |
| 0:44–0:60 | Tovar kartasi | Pastga tushilsa MXIK maydoni ko'rinadi. **Tizim MXIKni avtomatik qo'yib qo'ygan bo'ladi** (o'zining bazasidan). Namoyish uchun u belgilanib o'chiriladi. |
| 1:00–1:20 | Brauzer | «+» bilan yangi yorliq ochiladi, `tasnif.soliq.uz` yozilib Enter bosiladi. |
| 1:22–1:48 | tasnif.soliq.uz | «Найти» maydoniga skaner bilan shtrix-kod o'qitiladi, qidiruv tugmasi bosiladi; yashil «Возможно вы искали» bosiladi. |
| 1:50–2:07 | tasnif.soliq.uz | Natijada «Код ИКПУ» yozilgan son belgilanadi, sichqonchaning o'ng tugmasi → «Копировать». |
| 2:07–2:20 | Tovar kartasi | app.yespos.uz yorlig'iga qaytiladi, MXIK maydonida o'ng tugma → «Вставить». |
| 2:23–2:37 | Tovar kartasi | «MXIK o'lchov birligi» maydonida «дона (пэт бутылка) 1,25 литр» o'zi chiqadi; kerak bo'lsa ro'yxatdan boshqasi (masalan litr) tanlanadi. |
| 2:37–2:50 | Tovar kartasi → ro'yxat | «Saqlash» bosiladi, tovar saqlanadi. Har bir tovarga MXIK shu tartibda kiritiladi. |

**Videodagi muhim xulosa:** YesPOS shtrix-kod bo'yicha MXIKni **avtomatik to'ldiradi** (o'z global bazasidan).
Qo'lda qidirish faqat kod topilmagan yoki noto'g'ri bo'lgan holat uchun ko'rsatilgan.

---

## 2-bosqich. YesPOS va ASMO POS solishtirmasi

ASMO POS'da tekshirilgan joylar: `web/pos.html` (Ombor bo'limi, «Yangi mahsulot» oynasi, mahsulot oynasi `#detail`),
`bot/pos.py` (`mxik_code`, `add_product`, `edit_product`), `bot/inventory.py` (`inventory.mxik` ustuni).

| № | Oyna / funksiya | YesPOS'da | ASMO POS'da | Nima qilish kerak |
|---|---|---|---|---|
| 1 | Chap panel bo'limlari | Hisobotlar, Tovarlar, Ombor, Moliya, Xodimlar, Mijozlar, Sozlamalar | **Boshqacha.** Kassa, Ombor, Moliya, Hisobotlar, Sozlamalar. «Tovarlar» alohida emas, Ombor ichida | «Tovarlar» bo'limini alohida qilish (Ombor'dan ajratish) |
| 2 | Ochiq oynalar yorliqlari (tab) | Har oyna yangi yorliqda, ✕ bilan yopiladi | **Yo'q.** Bitta ko'rinish almashadi, mahsulot oynasi modal (`dialog`) | Yorliqlar qatori qo'shish: «Tovarlar», «Tov.: <nomi>» |
| 3 | Tovarlar menyusi plitkalari | Tovarlar, Kategoriyalar, Kiloli tovarlar, Narx teglarini chop etish, Seriyali tovarlar | **Boshqacha.** Ombor'da: Yangi mahsulot, Ta'minotchilar, Inventarizatsiya, Narx yorlig'i | Plitkalarni YesPOS tartibiga keltirish; Kategoriyalar alohida oynasi; Kiloli va Seriyali tovarlar filtri |
| 4 | Tovarlar jadvali | Artikul, Nomi, Tannarxi, Marja, Narxi, Qoldiq, Min.qoldiq, holat, O'lchov | **Boshqacha.** Katalog: SKU, Nomi, Narxi, Qoldiq | Ustunlar qo'shish: Tannarx, Marja %, Min.qoldiq, holat nuqtasi, O'lchov, **MXIK** |
| 5 | Qator belgilari ⓘ $ ↺ | Ma'lumot, narx, tarix | **Qisman.** Narx tarixi mahsulot oynasida bor | Qatorga 3 ta tez tugma qo'yish |
| 6 | «Ko'rsatish / Yashirish» ustunlar | Bor | **Yo'q** | Ustunlarni tanlash (brauzerda saqlanadi) |
| 7 | Qidiruv: nom / artikul / shtrix-kod | Bitta maydon | **Bor** (katalog qidiruvi va skaner) | O'zgarish shart emas |
| 8 | Toifa filtri, Yaratish | Bor | **Bor** (kategoriya filtri, «Yangi mahsulot») | Tugma nomlari va joyini YesPOS'dagidek qilish |
| 9 | Sahifalash, sahifadagi qatorlar | Bor | **Boshqacha** (aylantiriladigan ro'yxat) | Zarur emas; ixtiyoriy |
| 10 | Tovar kartasini ochish | Nomni bosish, yangi yorliqda to'liq forma | **Boshqacha.** Modal oyna, tahrirlash yig'ilgan bo'limda | Kartani to'liq forma qilib, YesPOS maydon tartibida joylash |
| 11 | Artikul | Avtomatik raqam | **Bor** (SKU) | Nomini «Artikul» qilish |
| 12 | Toifa | Ro'yxat | **Bor** (kategoriya) | O'zgarish shart emas |
| 13 | Asosiy yetkazib beruvchi | Ro'yxat | **Yo'q** (ta'minotchilar bor, lekin tovarga biriktirilmagan) | `inventory.supplier_id` va ro'yxat |
| 14 | Seriyali / Onlayn do'kon / QQS / Markirovkali | 4 ta katakcha | **Yo'q** (onlayn katalog hamma tovarni ko'rsatadi) | 4 ta belgi maydoni. QQS va markirovka hozircha faqat saqlanadi (fiskal modul yo'q) |
| 15 | Bir nechta shtrix-kod (chip) | Bor | **Boshqacha.** Bitta shtrix-kod/QR | Bir tovarga bir nechta shtrix-kod: alohida jadval, qidiruv hammasidan |
| 16 | O'lchov (Dona/kg…) | Bor | **Yo'q** (dona; vazn faqat BTS uchun gramm) | O'lchov maydoni (dona, kg, litr, metr, blok) |
| 17 | Og'irligi | Bor | **Bor** (gramm) | O'zgarish shart emas |
| 18 | Min.qoldiq | Bor | **Bor** (alohida «Ombor sanog'i» bo'limida) | Kartaning o'ziga ko'chirish |
| 19 | 1 blokda | Bor | **Yo'q** | Blokdagi dona soni maydoni |
| 20 | Narx turi (filial) va Valyuta | Bor | **Yo'q** (bitta do'kon, so'm). Ulgurji narx bor | Hozircha shart emas; Valyuta = UZS ko'rsatiladi |
| 21 | **MXIK** | Bor | **Bor** (17 raqam tekshiriladi) | Kartada YesPOS'dagi joyga (Narx qatoridan keyin) qo'yish |
| 22 | **MXIK o'lchov birligi** | Ro'yxat, MXIK kiritilgach chiqadi | **Yo'q** | Yangi maydon: kod + nomi (masalan «шт (пэт бутылка) 1,25 литр»). MXIK bo'sh bo'lsa yashiriladi |
| 23 | **Katalogdan MXIK topish** | Yo'q, qo'lda tasnif.soliq.uz | **Yo'q** | «Katalogdan topiş» tugmasi: shtrix-kod bilan tasnif.soliq.uz qidiruvini ochadi. Server orqali avtomatik qidiruv katalog API'si tekshirilgach (pastga qarang) |
| 23a | **Shtrix-kod bo'yicha MXIKni avtomatik to'ldirish** | Bor (ovozda aytildi: tizim o'zi qo'yadi) | **Yo'q** | Ikki manba: (a) ASMO'ning o'z bazasida shu shtrix-kodli boshqa tovarda MXIK bo'lsa, shuni taklif qilish (hozir qilsa bo'ladi); (b) tashqi katalog API'si (tekshirilgach) |
| 24 | Komitet | Matn maydoni | **Yo'q** | Komissiya (komitent) tovari uchun maydon: matn sifatida saqlash |
| 25 | «Qo'shimcha malumotlar» | Yig'iladigan bo'lim | **Boshqacha.** Ulgurji narx, rasm, narx tarixi, kirim | Bular shu bo'limga yig'iladi |
| 26 | O'chirish / Saqlash | Pastda, qizil va ko'k | **Qisman.** Saqlash bor; o'chirish alohida joyda | Ikkala tugmani pastga, YesPOS tartibida |
| 27 | Saqlagach ro'yxatga qaytish | Bor | **Boshqacha** (modal ochiq qoladi) | Saqlagach karta yorlig'i yopilib, ro'yxatga qaytish |
| 28 | Fiskal chekka MXIK va birlik uzatish | Bor (fiskal modul) | **Yo'q** (fiskal modul ulanmagan) | Uskuna yoki provayder ulanmaguncha faqat saqlanadi |

### Tashqi katalog bo'yicha eslatma

YesPOS'ning o'zida katalog qidiruvi yo'q: kassir brauzerda kodni qo'lda topadi va nusxalaydi. ASMO'da ikki yo'l bor:

1. **Oddiy (tavsiya):** kartada «Katalogdan topiş» tugmasi. U `tasnif.soliq.uz` ni shtrix-kod bilan yangi oynada ochadi.
   Kassir kodni nusxalaydi. Internetdan tashqari hech narsa kerak emas.
2. **Avtomatik:** server shtrix-kod bo'yicha katalogdan kod va birliklarni so'raydi va ro'yxat qilib ko'rsatadi.
   Buning uchun katalogning ochiq API manzili va shartlari aniqlanishi kerak. Rasmiy hujjatsiz manzilga ulanmayman.

### Videodan tashqari, lekin shu oynalarga tegishli

Bosh oynadagi Hisobotlar plitkalari va Tovarlar menyusidagi boshqa plitkalar (Kiloli, Seriyali tovarlar) boshqa videolarda
batafsil ko'rsatilgan. Ular `YESPOS_TAHLIL.md` da solishtirilgan; bu hisobot faqat shu videodagi oynalarni qamraydi.

---

## 3-bosqich. Tasdiq

Kodga o'tishdan oldin quyidagilarni tasdiqlang:

1. 4-bosqichda **shu videodagi oynalar** (Tovarlar menyusi, Tovarlar jadvali, Tovar kartasi, MXIK oqimi) qilinsinmi,
   yoki jadvaldagi hamma qatorlar (yorliqlar tizimi, chap panel tartibi ham)?
2. Katalog qidiruvi: 1-yo'l (tugma) yetarlimi?
3. Interfeys matnlari yangi lotin yozuvida bo'ladi (ö, ğ, ş, ç). Bu **butun kassa ekraniga** qo'llansinmi yoki faqat
   yangi/o'zgargan oynalarga?

---

## 4-bosqich natijasi (2026-12-11)

Tasdiqdan keyin qilingan ishlar. Savollarga javob kelmagani uchun quyidagicha qilindi: faqat shu videodagi oynalar;
katalog uchun tasnif.soliq.uz saytini ochadigan tugma; yangi lotin yozuvi faqat yangi oynalarda.

**Qo'shilgan oynalar** (chap panelda yangi «Tovarlar» bo'limi; xodim (kassir) uchun yashirin):

| Oyna | Nima bor | Skrinshot |
|---|---|---|
| Tovarlar menyusi | Tovarlar, Kategoriyalar, Kiloli tovarlar, Narx teglarini çop etiş, Seriyali tovarlar. Yuqorida ochiq oynalar yorliqlari (✕ bilan yopiladi) | `asmo_ekranlar/1_tovarlar_menyusi.jpg` |
| Tovarlar jadvali | Qidiriş (nom, artikul, istalgan shtrix-kod), Toifa, Yaratiş; 🔔 (kam qolgan/tugagan), «…» (belgilanganlarni kategoriyaga biriktiriş), Körsatiş / Yaşiriş. Ustunlar: № · i $ ↺ · belgi · Artikul · Nomi · Tannarxi · Marja · Narxi · Qoldiq · Min.qoldiq · Holat · Ölçov · MXIK. Nom bosilsa karta ochiladi; bitta natija qolsa Enter ham ochadi | `2_tovarlar_jadvali.jpg`, `3_korsatish_yashirish.jpg`, `7_jadval_mxik_bilan.jpg` |
| Kategoriyalar | Toifalar va tovar soni; bosilsa jadval shu toifa bilan ochiladi | `6_kategoriyalar.jpg` |
| Tovar kartasi «Tov.: nomi» | YesPOS tartibida: Artikul, Nomi, Toifa, Asosiy yetkazib beruvçi, 4 belgi, bir nechta shtrix-kod (chip, Enter bilan qo'shiladi), Ölçov / Oğirligi, Min.qoldiq / 1 blokda, Narx turi (Çakana/Ulgurji) / Narxi / Valyuta, MXIK / MXIK ölçov birligi (MXIK bo'sh bo'lsa yashirin), «Katalogdan topiş», Komitet, «Qöşimça ma'lumotlar», Öçiriş / Saqlaş. Saqlagach jadvalga qaytadi | `4_tovar_kartasi_yuqori.jpg`, `5_tovar_kartasi_mxik.jpg` |

**Server va baza:**
- `inventory` ga ustunlar: `unit`, `pack_qty`, `supplier_id`, `serial`, `online`, `vat`, `marked`, `mxik_unit`, `komitet`;
  yangi `product_barcodes` jadvali (qo'shimcha shtrix-kodlar). Migratsiya avtomatik, eski ma'lumot o'zgarmaydi.
- `POST /api/products/{id}` kartaning yangi maydonlarini qabul qiladi (faqat `unit` yuborilsa; eski oyna avvalgidek ishlaydi).
  MXIK o'chirilsa uning birligi ham o'chadi.
- Qo'shimcha shtrix-kod kassada, oflayn qidiruvda va `/api/lookup` da topiladi; boshqa tovarga takror berilmaydi.
- `POST /api/products/{id}/archive`: «Öçiriş». Tovar ro'yxatdan olinadi, savdo va ombor tarixi qoladi, shtrix-kodlari bo'shaydi.
  Telegram buyurtmasida band tovar o'chirilmaydi.

**Hali faqat saqlanadigan maydonlar:** «Onlayn dökonga tegişli», QQS, Markirovkali, Komitet, MXIK ölçov birligi.
Telegram katalogi va fiskal chek ularni hozircha ishlatmaydi (fiskal modul yo'q).

**Qilinmaganlari:** katalogdan avtomatik MXIK olish (rasmiy API kerak); shtrix-kod bo'yicha o'z bazadan taklif
(bir do'konda bir shtrix-kod faqat bitta tovarda bo'ladi, shuning uchun foydasiz); sahifalash (jadval 500 qatorgacha).

**Tekshiruv:** 42 ta avtomatik test o'tdi (yangisi: `yespos_test.test_product_card_mxik_unit_barcodes_and_archive`).
Sinov bazasida brauzerda: qidiruv → karta → MXIK + birlik + 2-shtrix-kod → saqlash; kassada 2-shtrix-kod bilan topish;
kilo tovar va ulgurji narx; o'chirish.
