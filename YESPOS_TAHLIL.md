# YesPOS 3.4.0 (`yespos_340.exe`) tahlili va ASMO kassa bilan solishtirish

**Fayl:** `Downloads\Telegram Desktop\yespos_340.exe`, 32 MB, Inno Setup 6.1 installeri.
Ichida "QPOS v1.1" yozilgan. Tahlil 2026-12-07 da qilindi.

**Qanday tekshirildi:** installer ishga tushirilmadi. U konteyner ichida `innoextract` bilan ochildi. Ekran nomlari
`app.so` dagi 399 ta manba fayl yo'lidan, yozuvlar esa dastur ichidagi o'zbekcha matnlardan olindi.

**Natija:** YesPOS va avval tekshirilgan `QPOS v1.1.rar` bitta dastur.
- `tpos.exe`, `pos_service.exe` va `data/app.so` fayllari baytma-bayt bir xil (SHA-256 mos keladi).
- Faqat o'rnatilgan nusxadagi log va uninstaller farq qiladi.
- Ilova Flutter'da (Windows) yozilgan. Lokal xizmati Go'da, bazasi SQLite. Fiskal modul bilan
  `localhost:3448` orqali ishlaydi.

## Bo'limlar (ekranlar) va bizdagi holat

| № | YesPOS bo'limi (manba papkasi) | Nima qiladi | ASMO kassada |
|---|---|---|---|
| 1 | **Kirish** (`login_page`: first → first_half → third) | Login/parol → filial tanlash ("Filialni tanlang") → kassani tanlash ("Kassani tanlang") | Kassa + parol bitta oynada. Filial yo'q (bitta do'kon) |
| 2 | **Qulf ekrani** (`lock_page`, `pin_code_dialog`) | Soat, 4 xonali PIN, raqamli klaviatura. "Ekran qulfiga qaytish" | "Kassani qulflash" sahifani qayta yuklaydi, parol bilan kiriladi |
| 3 | **Smena yopiq** (`shift_closed/open_shift_view`) | "Ish boshlash uchun smena oching", boshlang'ich summa | Bor (smena paneli) |
| 4 | **Asosiy oyna, chap qism** (`orders_part`) | **Ochiq cheklar yorliqlari** ("Yangi chek", maksimal son bor); shtrix-kod/nom qidiruvi; buyurtma ro'yxati (jadval); "Tanlanganlar" tovar plitkalari; ekrandagi kalkulyator va harf klaviaturasi ("Smart klaviatura") | Ro'yxat ko'rinishidagi katalog va savatcha bor. **Yorliqlar, jadval, plitkalar, ekran klaviaturasi yo'q** |
| 5 | **Asosiy oyna, o'ng qism** (`drawer_part`) | Tugmalar to'ri: mijoz, sotuvchi (agent), disaggregatsiya, SKU, qulf, qaytarish, cheklar, pul qutisi. To'lov tugmalari **Naqd (F6)**, **Plastik (F7)**, **Bo'lish (F8)**. Jami summa, "chop etilsinmi" belgisi, reklama banneri | To'lov maydonlari va F6/F7/F8/F9 bor. **Tugmalar to'ri yo'q** |
| 6 | **Qatorni tahrirlash** (`operation_on_product_dialog`) | Qatorni bosganda: soni, narxi, **qator chegirmasi**, jami, seriya | Faqat sonini o'zgartirish. **Qator chegirmasi yo'q** |
| 7 | **Naqd to'lov** (`payment_with_cash_dialog`) | Mijoz bergan pul → **Qaytim** | Yo'q (summa aynan kiritiladi) |
| 8 | **Bo'lib to'lash** (`payment_divided_dialog`) | Naqd, karta, Click, Payme, bonus, o'tkazma va qarz | Bor (5 ta usul). Bonus va o'tkazma yo'q |
| 9 | **Cheklar** (`checks_page`) | Ro'yxat, raqam bo'yicha qidirish, chek ko'rinishi, sinxron holati | Bor ("Cheklar"). Raqam bo'yicha qidirish yo'q |
| 10 | **O'chirilgan cheklar** (`deleted_tickets_page`) | Kassir o'chirgan chek va qatorlar jurnali: kim, qachon, nima | **Yo'q.** O'g'irlikka qarshi muhim nazorat |
| 11 | **Qaytarish** (`return_page`) | Chap: chek tovarlari, o'ng: qaytariladiganlar. "Barcha mahsulotni qaytarish", "To'lovsiz qaytarib olish" | Bor (dialog). **"Hammasini qaytarish" tugmasi yo'q** |
| 12 | **Smenalar / Z hisobotlar** (`shifts_page`, `z_report_page`) | Ochilgan va yopilgan vaqt, kim ochgan, sotuv va qaytarishlar, yuklanmagan cheklar soni | Bor |
| 13 | **Tranzaksiyalar** (`transaction_page`) | Mijoz qarzi, qarz to'lovi, to'lov turi, inkassatsiya | Bor ("Nasiyalar", "Pul kirim/chiqim") |
| 14 | **OFD** (`ofd_page`) | Fiskal modul ma'lumotlari, Z hisobotni OFD'da ochish va yopish | Yo'q (uskuna kerak) |
| 15 | **Sozlamalar** (`settings_page`, 16 bo'lim) | Printer (qog'oz, cheti, logo, QR), chek chop etish, skaner (COM port), tarozi, til, keshbek, chegirma kartasi, Click/Payme, markirovka (ASL BELGISI), kompyuter nomi, Prechek, qisqa tugmalar, qoldig'i yo'q tovarlarni ko'rsatish | Qog'oz, chek matni va avto-chop bor. Qolganlari uskuna yoki shartnomaga bog'liq |
| 16 | **Prechek** | To'lovdan oldin mijozga dastlabki chek | Yo'q |

## Haqiqiy ekran (yespos.uz rasmlari bo'yicha)
Ilova ishga tushirilmadi. Kassir oynasining haqiqiy ko'rinishi yespos.uz saytidagi ochiq reklama rasmlaridan
olindi (`hero-mono.webp`, `bundle-mono.webp`). Ekran tuzilishi quyidagicha:
- **Chap qism, yuqoridan pastga:**
  - buyurtma jadvali (№, Nomi/SKU, Narxi, Miqdor, Chegirma, Summa);
  - yorliqlar ("Tanlanganlar", ochiq cheklar, "+ Yangi chek");
  - shtrix-kod va qidiruv;
  - mahsulotlar jadvali (SKU, Nomi, Narxi, Qoldiq).
- **O'ng qism, yuqoridan pastga:**
  - to'rtta katta tugma: O'chirish, Cheklar, Klient, Bloklash, yonida onlayn belgisi;
  - raqamli klaviatura: `1 2 3 Miqdor / 4 5 6 ABC / 7 8 9 Qidirish / 00 0 . ✕`;
  - to'lov tugmalari va jami summa.

## Admin paneli (app.yespos.uz) bo'limlari
Kassa ilovasidan tashqari YesPOS'ning brauzerdagi boshqaruv paneli bor. Uning menyusi saytning ochiq JS faylidagi
`navbarLinks` va `*Menu` ro'yxatlaridan olindi (2026-12-07). Tizimga kirilmadi. YouTube'dagi `@yespos` video darslari
ham shu bo'limlarni ko'rsatadi.

| Menyu | Bo'limlar | Bizda |
|---|---|---|
| **Hisobotlar: savdo** | Savdo paneli, cheklar, savdo tarixi, mijozlar tahlili, chegirmalar, bot shikoyatlari, bonuslar, toifalar bo'yicha savdo | Hisobot, cheklar, kunlik Excel/PDF bor. Toifalar bo'yicha savdo, mijozlar tahlili, bonus yo'q |
| **Hisobotlar: kassa** | Smenalar, kassa operatsiyalari | Bor (Z hisobotlar, pul kirim/chiqim) |
| **Hisobotlar: ombor** | Ombor qiymati, sana bo'yicha qoldiq, filiallar bo'yicha qoldiq, harakatlar hisoboti | Harakatlar jurnali va o'rtacha tannarx bor. **Sana bo'yicha qoldiq hisoboti yo'q** |
| **Hisobotlar: tahlil** | ABC va XYZ tahlil | **Yo'q** |
| **Mahsulotlar** | Ro'yxat, toifalar, tanlanganlar, tezkor sotuv tugmalari, tarozi, narx yorlig'i chop etish, seriyali tovarlar, narxlar tarixi | Ro'yxat, toifalar, tanlanganlar bor. **Narx yorlig'i va shtrix-kod chop etish, narxlar tarixi, tarozi yo'q** |
| **Ombor** | Kirim (buyurtma), ta'minotchilar, filiallar aro ko'chirish, inventarizatsiya, realizatsiya, qayta baholash, qoldiqni to'g'rilash, bron | Kirim, inventarizatsiya (qayta sanash), Excel yuklash, Telegram buyurtma bandlari bor. **Ta'minotchilar va ularga qaytarish, qayta baholash hujjati yo'q** |
| **Moliya** | Ta'minotchiga to'lov va hisob-kitob, mijoz qarzi va hisob-kitobi | Mijoz qarzi (nasiya) bor. **Ta'minotchi bilan hisob-kitob yo'q** |
| **Xodimlar** | Xodimlar, login/parol, huquqlarni cheklash | Har kassaga parol bor. **Xodim bo'yicha huquqlar yo'q** |
| **Mijozlar** | Mijozlar ro'yxati, mijoz sharhlari | Nasiya mijozlari bor |
| **Sozlamalar** | Balans, umumiy, narx yorlig'i shabloni, Telegram xabarnomalari, SMS, valyutalar, narx turlari (ulgurji/chakana), chek, promo aksiyalar, kassalar, filiallar, to'lov turlari, o'lchov birliklari, hisoblar, seanslar | Kassalar, chek matni, Telegram hisobot bor. **Narx turlari, promo aksiya, o'lchov birliklari yo'q** |

Video darslardagi qo'shimcha mavzular: yaroqlilik muddatini nazorat qilish, QQS yoqish, MXIK kodlar, o'rtacha tannarx,
tovarni ta'minotchiga qaytarish, "tikilgan pul va sof foyda" hisoboti, rastada yo'q tovarlarni hisobdan chiqarish.

## Shu tahlil asosida qo'shilganlar
1. Kassa ekrani yuqoridagi haqiqiy YesPOS tartibida.
   - Chap qism: buyurtma jadvali, yorliqlar ("★ Tanlanganlar" va cheklar), qidiruv, mahsulotlar jadvali
     (★ tanlash, "Ombor") va pastda holat qatori (kassa, hodim, smena, aloqa, sinxronizatsiya).
   - O'ng qism: O'chirish, Cheklar, Klient, Bloklash tugmalari va raqamli klaviatura.
     - Miqdor: tanlangan qator sonini yozadi.
     - Qidirish va ABC: qidiruv maydoniga o'tadi.
     - ✕: tozalaydi.
   - Undan keyin: amal tugmalari, chegirma, Naqd (F6), Plastik (F7), To'landi (F9).
   - Klaviaturadan: ↑/↓ qatorni tanlaydi, Delete o'chiradi, Enter son va chegirma oynasini ochadi.
2. Bir vaqtda bir nechta ochiq chek (yorliqlar, 6 tagacha).
3. Qatorni bosganda dialog: soni, qator chegirmasi (so'm/%), o'chirish. Qator chegirmasini server ham tekshiradi.
4. Naqd to'lov dialogi: mijoz bergan pul va qaytim, ekrandagi raqamli klaviatura.
5. O'chirilgan cheklar va qatorlar jurnali: serverga yoziladi, kassir va smena bilan.
6. Prechek: to'lanmagan dastlabki chek.
7. Qaytarishda "Hammasini qaytarish" tugmasi.
8. Cheklar ro'yxatida chek raqami bo'yicha qidirish.

## Qo'shilmaganlar
- **Uskuna yoki shartnoma kerak:** fiskal modul/OFD, Click/Payme API, ASL BELGISI markirovka va disaggregatsiya,
  tarozi (COM port), bonus va keshbek kartalari.
- **Bizda ma'nosi yo'q:** bir nechta filial, reklama banneri.

## Darsliklar bo‘yicha ASMO holati — 2026-12-09

Kanalning ochiq postlaridagi sarlavhalar va video havolalari hamda YesPOS virtual kassa qo‘llanmasi joriy ASMO kodi bilan solishtirildi. Ayrim video havolalarini to‘liq ko‘rish imkoni bo‘lmadi. Quyidagi holatlar kanal tavsiflari va ASMO kodiga asoslangan. [YesPOS darsliklari](https://t.me/s/YesPOS_darsliklar) · [Virtual kassa qo‘llanmasi](https://yespos.uz/assets/YesPOSuz.pdf#page=5)

| Ish jarayoni | ASMO kodi va qolgan ish |
|---|---|
| Mahsulot yaratish, import va takroriy kirim | Katalog, ombor kirimi, ta’minotchi hujjati, Excel importi va o‘rtacha tannarx bor. YesPOS global katalogi bilan ulanish tasdiqlanmagan. |
| Sotuv, bo‘lib to‘lash, qaytim, prechek va mijoz qaytarishi | Lokal kassada bor. QR bilan fiskal chek chiqarish uchun OFD integratsiyasi kerak. |
| Smena, X/Z hisobotlari, naqd harakati | Lokal smena hisobi bor. Fiskal smena va fiskal Z hisoboti qurilma yoki provayder orqali bajariladi. |
| Tikilgan pul, foyda, o‘rtacha tannarx va tovar harakati | Ombor qiymati, tannarx, marja, toifa bo‘yicha tahlil va harakat tarixi bor. Tannarxi noma’lum mahsulot foydasini hisoblash uchun kirim ma’lumoti kerak. |
| Narxni yangilash, toifaga biriktirish va MXIK | Kassada kategoriya yaratish yoki tanlash, toifa bo‘yicha filtrlash, yangi tovarning MXIKini kiritish va chakana narx tarixini ko‘rish qo‘shildi. Narxlar jurnali shu o‘zgarishdan keyingi chakana narxlarni qayd etadi. Ko‘p tovarli qayta baholash hujjati alohida oqim. |
| Tovar qoldig‘ini to‘g‘rilash, sanash va rastada yo‘q mahsulotlar | Mahsulot bo‘yicha fakt sanoq va sabab bor. Bir nechta mahsulot uchun bitta inventarizatsiya hujjati va sanalmagan tovarlar bo‘yicha taqqoslash qolgan. |
| Yaroqlilik muddati, ta’minotchiga qaytarish, nasiya va to‘lov | Yaroqlilik muddati bo‘yicha tahlil, ta’minotchi hisobi va mijoz nasiya daftari bor. |
| Xodim loginlari va huquqlari | Har kassaga parol bor. Xodim kesimida login hamda chegirma va qaytarish huquqlari qolgan. |
| XPrinter va etiketka | Qog‘oz o‘lchami, chek chop etish va Code128/EAN‑13 yorliqlari bor. Qurilma drayveri va Windows chop etish navbati qurilmada tekshiriladi. |
| Kilogramm savdosi va Wi‑Fi taroziga tovar yuborish | ASMO ombori miqdorni donada saqlaydi. Vazn bilan savdo va taroziga ma’lumot uzatish uchun tarozi protokoli va o‘lchov birliklari bo‘yicha o‘zgarishlar kerak. |
| QQS, fiskal chek va fiskal modulga to‘lov | MXIK saqlanadi. Fiskal chek, QQS qaydi va fiskal xizmat hisobi provayder va biznes sozlamalariga bog‘liq. |
| YesPOS ID, YesPOS obuna to‘lovi, kompyuter soati | Darslarda xizmatga xos amallar va Windows sozlamalari ko‘rsatilgan. ASMO smena va hisobot vaqtini Toshkent vaqt zonasida hisoblaydi. |

## Mahalliy video eksportidagi darslar

Manba — 2026-12-09 dagi `ChatExport_2026-12-09` eksporti. 34 ta MP4 faylning umumiy davomiyligi taxminan 2 soat 1 daqiqa. Har videoning davomiyligi bo‘ylab vaqt belgilari bilan ajratilgan jami 481 ta kadr tekshirildi. Tahlil ekran dalillariga asoslanadi, ovozli izohlarning to‘liq va tekshirilgan transkripti olinmadi. Qavs ichidagi raqam Telegram postini bildiradi. ASMO holati lokal kod bo‘yicha qayd etilgan. [Kanal](https://t.me/s/YesPOS_darsliklar)

| Dars va vaqt | Videoda ko‘rsatilgan amallar | ASMO bilan solishtirish |
|---|---|---|
| **1. Mahsulotlar va qabul** (2), 00:30–03:30, 05:00–07:29, 09:29–11:59 | Yetkazib beruvchi yaratiladi. Qabul hujjatida yangi tovarning nomi, kodi va o‘lchov birligi kiritiladi. Bir hujjatda donalik va kilogrammlik tovarlar, miqdor, tannarx, marja va sotuv narxi to‘ldiriladi. Hujjat saqlanib tasdiqlanadi, so‘ng qoldiq katalogda tekshiriladi. | Ko‘p qatorli ta’minotchi kirimi va o‘rtacha tannarx bor. Qabul ichidan yangi tovar yaratish, qoralama/tasdiq bosqichlari, kg birligi va qator marjasidan sotuv narxini to‘ldirish alohida ishlanadi. |
| **2. Kassa, bo‘lib to‘lash va qaytarish** (6), 00:29–01:54, 02:37–03:48, 04:17–05:00 | PIN’dan keyin nom/kod bilan mahsulot topiladi va tanlanganlarga biriktiriladi. 2 300 so‘mlik chek 1 300 naqd va 1 000 plastik qilib bo‘linadi. Cheklar tarixidan asl chek tanlanadi va qaytarish oynasida kerakli qator o‘tkaziladi. | Tanlanganlar, ochiq cheklar, bo‘lib to‘lash va asl chek asosida qisman qaytarish bor. Xodim PIN’i, Humo/Uzum/bonusning alohida hisoblari va fiskal tasdiq qolgan. |
| **Kompyuter soati** (7), 00:28–01:09 | Windows soatidan sana-vaqt sozlamalari ochiladi, vaqt zonasi tanlanadi va sinxronlash tugmasi bosiladi. | ASMO hisobotlari Toshkent vaqt zonasidan foydalanadi. Ishchi qurilma va server vaqti mosligini o‘rnatish vaqtida tekshirish kerak. |
| **Rongta tarozisining Wi‑Fi sozlamasi** (8), 00:32–01:51, 03:11–06:22 | Tarozi klaviaturasi orqali Wi‑Fi sozlanadi, oxirida telefon orqali shu tarmoq ma’lumoti va tarozidagi holat tekshiriladi. | O‘rnatish dalillarida tarozi modeli, tarmoq manzili va ulagichini yozish kerak. Tarozi protokoli qurilmada tekshiriladi. |
| **4. Rongta’ga mahsulot yuborish** (11), 00:31–01:32 | Kilogrammli tovarlarda tarozi kodi va narx tekshiriladi. Ro‘yxat yuklanadi, Windows’dagi Rongta dasturida qurilmaga uzatish va uzatish jurnali ko‘rsatiladi. | ASMO uchun tarozi kodi, birlik narxi va mahsulot eksporti kerak. Fayl formati hamda uzatish tartibi qurilma modeliga bog‘liq. |
| **5. Tikilgan pul va foyda** (12), 00:44–01:27 | Hisobotdan inventarizatsiya qiymati ochiladi. Narx turi va toifa bo‘yicha ombordagi tovarning umumiy sotuv qiymati, tannarxi va ularning farqi ko‘rinadi. Misolda 661 400 − 524 500 = 136 900 so‘m. | Qoldiqning taxminiy marjasi hisob davrida sotilgan tovar marjasidan alohida ko‘rsatilishi kerak. Noma’lum tannarxni nol deb hisoblamaslik lozim. |
| **Fiskal modul uchun Paynet to‘lovi** (13), 00:09–00:43 | Paynet’da fiskal modul xizmati topiladi, identifikator va to‘lov summasi kiritiladi, muvaffaqiyat holati tekshiriladi. | Savdo chekidagi to‘lovdan mustaqil tashqi xizmat hisobi. Videodagi summa o‘sha amaldagi misol. |
| **6. XPrinter qog‘oz o‘lchami** (15), 00:44–02:13 | Windows’da printerlar ro‘yxatidan Xprinter XP‑365B tanlanadi. Drayverning chop etish sozlamasida etiketka eni va bo‘yi belgilanadi. | ASMO’dagi chek yoki etiketka o‘lchamini drayverdagi haqiqiy rulon o‘lchami bilan bir xil qilish va test yorlig‘i chiqarish kerak. |
| **7. Etiketka shabloni** (16), 00:31–04:37, 04:52–06:09 | Narx belgisi shablonida mm o‘lcham, shrift, joylashuv, nom, narx va barkod tanlanadi. Shablon saqlanadi, mahsulotlar va nusxa soni belgilanib, chop etish oldidan ko‘rinish tekshiriladi. | Code128/EAN‑13 va oddiy etiketka bor. Saqlanadigan shablon, o‘zgaruvchan maydonlar va bir chop etishda tanlangan mahsulotlarning nusxalari alohida tekshiriladi. |
| **8. Smena** (17), 00:28–01:53, 02:21–03:32 | Kassada smena ochiladi va smena oynasida to‘lov turlari kesimidagi summa ko‘riladi. Yopilgach kassada smena ochish ekrani chiqadi. Veb hisobotida sana, holat, ochgan va yopgan xodim hamda to‘lovlar ko‘riladi. | Smena, X/Z, naqd farqi va tarix bor. Alohida xodim identifikatori bilan ochish/yopish auditi qolgan. |
| **9. Prechekdan QR chek** (18), 00:24–01:01 | Cheklar tarixidan prechek tanlanadi. Tafsilotidagi «To‘lov» bosilib, yozuvning prechek holati o‘zgaradi. | ASMO precheki va qayta chop etish bor. Video yopilgan savdoni ikkinchi marta yozmasdan oldingi prechekni fiskal chek bilan bog‘lash zarurligini ko‘rsatadi. |
| **Fiskal Z hisobotini tiklash** (19), 00:29–01:27 | Eski fiskal sessiya ochiq degan xato ko‘rsatiladi. Kassa menyusida fiskal Z yopish va ochish amallari bajarilib, ochilganlik tasdig‘i olinadi. | Lokal smena va fiskal sessiya holati alohida saqlanishi, qurilma javobi tekshirilishi va takror yuborishda holat mos kelishi kerak. |
| **10. Takroriy kirim** (20), 00:45–02:15 | Ombordan yangi qabul ochiladi, ta’minotchi va mavjud tovar qidiriladi. Miqdor, kelish narxi, marja va sotuv narxi hujjatda ko‘rinadi. Bir nechta SKU birga qabul qilinadi. | Mavjud mahsulotga va ko‘p qatorli ta’minotchi hujjatiga kirim bor. Narx o‘zgarishini qabulda alohida tasdiqlash va jurnalga bog‘lash qolgan. |
| **11. Kilogrammli tovar va kod** (21), 00:29–00:58, 01:42–03:23 | Mavjud kg mahsuloti qidirilib qabul qatoriga qo‘shiladi. Yangi tovar uchun «Kilogramm» birligi va kodi tanlanadi. Takroriy kod rad qilinadi. Miqdor, tannarx va marja hujjatda to‘ldiriladi. | Shtrix-kod takroriga tekshiruv bor. Sotiladigan vazn va BTS uchun mahsulot og‘irligi alohida. Kg miqdori kirim, chek, qaytarish va sanoq bo‘ylab bir xil birlikda yurishi kerak. |
| **YesPOS obuna to‘lovi** (22), 00:15–01:42 | Telefon to‘lov ilovasida YesPOS xizmati tanlanadi, tashkilot ID va summa kiritiladi. Veb panelda balans va tranzaksiyalar tarixi tekshiriladi. | YesPOS obunasiga oid jarayon. ASMO kassasining kunlik tushumi va mijoz to‘lovi bundan mustaqil. |
| **12. Global katalog** (23), 00:30–01:45 | Qabulda shtrix-kod mahalliy qidiruvda topilmasa global qidiruv tugmasi bosiladi. Topilgan nom qatorga tushadi, miqdor va narx keyin kiritiladi. | ASMO mahalliy katalogdan qidiradi. Tashqi katalog uchun qonuniy ma’lumot manbasi, topilmadi holati va qo‘lda tasdiqlash kerak. |
| **13. Yaroqlilik muddati** (24), 02:02–04:03, 04:19–06:05 | Tovar seriyali qilib belgilanadi. Ogohlantirish uchun kun chegaralari kiritiladi. Kirim qatorlarida har partiya muddati yozilib, tasdiqlanadi. Seriyali tovarlar ro‘yxatida partiya qoldig‘i ranglar bilan ajratiladi. | ASMO kirimda muddatni va mavjud partiyalarni hisoblaydi. Har mahsulotga sariq/qizil chegara hamda aniq partiyani tanlab sotish yoki chiqarish qo‘shimcha talab. |
| **14. Xodim loginlari va huquqlari** (25), 01:11–04:20, 04:44–09:28 | Xodimga ruxsat etilgan filial, kassadagi PIN, veb login/parol va maksimal chegirma beriladi. Huquqlar bo‘lim va amal bo‘yicha belgilanadi. Xodim bilan kirilganda ruxsatli menyular chiqadi, taqiqlangan bo‘lim rad etiladi. | ASMO kassa paroli kassani ajratadi. Xodim hisobi, PIN, maksimal chegirma, qaytarish, chekni o‘chirish va hisobot huquqlari serverda tekshirilishi kerak. |
| **15. Nasiya va qarz to‘lovi** (26), 00:47–01:35, 02:06–03:10, 03:57–06:19 | Chekka mijoz biriktiriladi va qarzga sotiladi. Kassadagi mijoz tranzaksiyasidan qarz qabul qilinadi. Veb moliya panelida debet, kredit va qolgan qarz ko‘riladi. Misolda 85 qarzga 80 to‘lanadi, 5 qoladi. Asl chek hisoboti saqlanadi. | Nasiya va qisman qarz to‘lovi bor. Davr boshidagi va oxiridagi balans, davr harakati va asl chek bilan bog‘lanishni bitta hisobotda tekshirish kerak. |
| **16. YesPOS Scale’ga yuklash** (27), 00:29–01:12 | Kg tovarlari ro‘yxatida tarozi kodi va narx ko‘rinadi. Fayl yuklangach Windows yordamchisida CSV manzili, davriy tekshirish va qo‘lda yuklash amali ko‘rsatiladi. | Rongta bilan mosligi qurilmada tekshiriladi. ASMO eksporti va yordamchi dastur yuborish natijasini har qurilma bo‘yicha qayd etishi kerak. |
| **17. Tashkilot ID’si** (28), 00:06–00:31 | ID veb paneldagi hisob ma’lumotida va kassa pastidagi holat satrida ko‘rsatiladi. | ASMO kassa identifikatori mavjud. YesPOS tashkilot ID’si shu provayder xizmatlariga tegishli. |
| **18. Ta’minotchiga qaytarish** (29), 00:57–01:39, 01:53–04:01 | Boshlang‘ich qoldiq tekshiriladi. Qabul bo‘limida ta’minotchi va «Qaytarish» turi tanlanadi, tovar miqdori ko‘rsatiladi. Yangi hujjat alohida tasdiqlanadi. Misolda 81 dona 10 donaga kamayib, 71 qoladi. | Qaytarish va ta’minotchi balansini yangilash bor. Ombor ta’siri faqat hujjat tasdiqlanganda boshlanadigan qoralama oynasi qolgan. |
| **19. Mahsulotga QQS biriktirish** (30), 01:00–01:45, 02:00–02:45 | Tovarlar belgilanadi, amallar menyusidan ommaviy QQS sozlash ochiladi va tanlangan stavka saqlanadi. Namoyishda alohida tovarlar va ro‘yxatdagi barcha tovarlar tanlanadi. | ASMO’da mahsulot soliq profili va fiskal qatordagi QQS ma’lumoti kerak. Videodagi stavkalar joriy soliq qoidasini tasdiqlamaydi. |
| **20. Mahsulotni o‘chirish** (31), 00:57–01:40, 02:08–02:37 | Yakka tovarning qoldig‘i tekshiriladi, kartadan o‘chirish tasdiqlanadi. Ro‘yxatda bir nechta tovar belgilansa, ommaviy amal ham tasdiq so‘raydi. | ASMO katalogida faol bo‘lmagan qilish bor. Ommaviy arxivlashda band va qoldiq tekshirilishi, tarixiy cheklar saqlanishi kerak. |
| **21. Qoldiqni to‘g‘rilash** (32), 01:29–02:23, 02:59–05:04, 05:22–07:09 | Tuzatish hujjati filial, narx turi va sabab bilan ochiladi. Yo‘qotish yoki shikastlanish bo‘yicha tovarlar qo‘shilib, oldingi qoldiq, chiqim va keyingi qoldiq solishtiriladi. Saqlangan hujjat tasdiqlangach ombor o‘zgaradi. | ASMO fakt sanoq va sabab saqlaydi. Ko‘p qatorli yo‘qotish yoki shikastlanish hujjati, hisobdan chiqim qiymati va tasdiq bosqichi alohida kerak. |
| **22. Tannarxni qayta narxlash** (33), 00:57–01:26, 02:23–04:03, 04:17–05:00 | Ombordan qayta narxlash buyrug‘i ochiladi. Narx turi tanlanadi, tovarlar qo‘shiladi, eski/yangi tannarx va marja ko‘rinadi. Tannarx va marja maydonlari o‘zaro qayta hisoblanadi. Saqlashdan so‘ng hujjat faollashtiriladi. | ASMO kirimdan o‘rtacha tannarx hisoblaydi. Kirimsiz qayta baholash, saqlangan qoldiq qiymatiga ta’sir va sababli tasdiq alohida kerak. |
| **23. Sotuv narxini tahrirlash** (34), 01:04–01:36 | Tovar ro‘yxatida narx katagi bosiladi, yangi sotuv narxi yozilib saqlanadi. Marja yangi sotuv narxi bo‘yicha o‘zgaradi. | ASMO mahsulot oynasida narxni tahrirlash va chakana narx tarixi bor. Ro‘yxat katagidan tez tahrirlash va xodim huquqini bog‘lash qolgan. |
| **24. Kategoriya va ommaviy biriktirish** (35), 00:45–01:44, 02:14–02:59 | Kategoriya nomi, ota kategoriya, ruxsatli filial va ko‘rinish parametrlari saqlanadi. Tovarlar ro‘yxatidan bir nechta qator belgilanib, hammasiga bitta kategoriya biriktiriladi. | ASMO katalogida yakka kategoriya va filtr bor. Kategoriya daraxti, nomini bitta joydan tahrirlash va ommaviy biriktirish qolgan. |
| **25. Tovar harakati** (36), 00:46–02:18 | Tovar qidirilib harakat tarixi ochiladi. Sana oralig‘i bo‘yicha hujjat, amal turi, filial, oldingi qoldiq, harakat, yangi qoldiq, tannarx va narx ko‘riladi. | **Qilindi (2026-12-11):** Tovarlar ro‘yxatidagi ↺ «Tovar tarixi» yorlig‘ini ochadi (pastdagi bo‘limga qarang). |
| **26. Ko‘p mahsulotli inventarizatsiya** (39), 00:29–01:13, 01:43–02:41, 02:56–04:09 | Yangi sanoq hujjatiga sana, filial, narx turi va izoh kiritiladi. Har qatorda tizim va fakt soni, summalar va tafovut ko‘rinadi. Qoralamani tekshirgach tasdiqlash va eksport mavjud. | ASMO bir mahsulotni sanaydi va qoldiq o‘zgargan bo‘lsa eskirgan sanoqni rad etadi. Hujjat bo‘yicha saqlash, tafovut, tasdiqlash va eksport qolgan. |
| **27. Sanalmagan tovarlar** (40), 00:29–01:56, 02:10–02:54 | Tasdiqlangan sanoq hujjatlari belgilanadi. «Sanalmagan tovarlar» orqali tanlangan hujjatlarda uchramagan tovarlar uchun alohida qoralama yaratiladi. Unda tizim qoldig‘i fakt bilan taqqoslanadi va keyin tasdiqlanadi. | Ombor doirasi aniq berilishi kerak. Sanalmagan mahsulot «nol sanaldi»dan alohida turadi. Qoldiq faqat ko‘rib chiqilib tasdiqlangach o‘zgaradi. |
| **28. O‘rtacha tannarx** (41), 00:28–01:38, 02:06–03:30 | Ikki kirim bir SKU qoldig‘ida birlashadi. Misolda 10 × 1 000 va 10 × 1 100 jami 21 000 so‘m, 20 donaga bo‘linganda o‘rtacha tannarx 1 050 so‘m. | ASMO vaznli o‘rtacha tannarxni hisoblaydi. Kasrli kg va tannarx aniqligi uchun shu nazorat misoli alohida takrorlanadi. |
| **29. MXIK va o‘lchov birligi** (42), 00:42–00:57, 01:25–02:50 | Tovar shtrix-kod orqali topiladi. Milliy katalogda shu kod qidirilib mos MXIK olinadi; tovar kartasiga MXIK kiritilib, mos o‘lchov birligi tanlanadi. | ASMO MXIKni saqlaydi. Milliy katalogdan qidirish, mos fiskal o‘lchov birligini saqlash va chek qatoriga uzatish qolgan. |
| **30. Printer navbatini tozalash** (43), 00:30–01:30 | Windows’da XP‑80 printer navbati ochiladi, navbatdagi hujjatlar ko‘riladi va navbat tozalanadi. | Bu Windows amali. ASMO’da qayta chop etish ombor yoki to‘lovni takror yozmasligi kerak. |

### ASMO uchun qabul mezonlari

1. **Xodim va smena.** Kassir o‘z PIN’i bilan kiradi. Server ruxsatsiz qaytarish yoki limitdan ortiq chegirmani rad etadi. Chek, qaytarish va smenada amalni bajargan xodim saqlanadi.
2. **Ombor hujjatlari.** Qoralama qoldiqni o‘zgartirmaydi. Tasdiq bir nechta qatorni bitta tranzaksiyada qo‘llaydi. Tarmoq uzilganda takror yuborish qoldiqni ikki marta o‘zgartirmaydi. Oraliqda sotuv yoki band o‘zgarsa, ziddiyat ko‘rsatiladi.
3. **Inventarizatsiya.** Tizim va fakt miqdori hamda qiymat farqi ko‘rsatiladi. Sanalmagan, nol sanalgan va ortiqcha mahsulotlar ajraladi. Yakuniy hujjatni eksport qilish va harakat jurnalidan ochish mumkin.
4. **Kilogramm va tarozi.** Kasrli vazn kirim, kassa va qaytarishda yo‘qolmaydi. Tarozi kodi va vazn shtrix-kodi to‘g‘ri mahsulotga moslanadi. Narx va tannarx tegishli birlik asosida hisoblanadi.
5. **Fiskal chek.** Asl savdo, lokal chek va provayderning fiskal identifikatori bir-biriga bog‘lanadi. Provayder javobi yo‘qolsa, qayta urinishdan oldin avvalgi so‘rov holati tekshiriladi. Qayta chop etish mavjud chekni ishlatadi.
6. **Hisobotlar.** Omborning sotuv qiymati, tannarxi va kutilayotgan marjasi alohida. Sotilgan tovar foydasi o‘sha chekdagi tannarx asosida chiqadi. Nasiya to‘lovi savdo tushumini ikkinchi marta oshirmaydi.

### Kodni tekshirishda aniqlangan tafsilotlar

- **Tarixiy qoldiq qiymati.** `stock_on` tanlangan sanadagi miqdorni keyingi harakatlardan tiklaydi va o‘sha sanadagi saqlangan chakana narx hamda tannarxni ishlatadi. Hisobotda tannarx yozilmagan mahsulotlar soni ko‘rsatiladi. [Qoldiq hisoboti](bot/tahlil.py)
- **Harakat tarixi.** Mahsulot harakatlari sana va amal turi bo‘yicha filtrlanadi. Yozuvda oldingi va keyingi miqdor, hujjat raqami, kassa hamda mavjud tannarx ko‘rinadi. [Ombor kodi](bot/inventory.py)
- **Narx jurnali.** Chakana narx o‘zgarishi jurnalda yoziladi. Qayta baholash tannarx tarixini yangilaydi. Ulgurji narx jurnali ochiq. [Katalog kodi](bot/katalog.py)
- **Kirim va qaytarish.** Ta’minotchi hujjati tasdiqlanganda qoldiq va balans bitta tranzaksiyada o‘zgaradi. Takroriy tasdiq mavjud natijani qaytaradi. [Ta’minotchi kodi](bot/suppliers.py)

### Funksiyalarni ko‘chirish tartibi

| Ustuvorlik | Ish | Qabul misoli |
|---|---|---|
| 1 | Xodimlar, huquqlar va audit | Pul, chegirma, qaytarish va ombor tasdig‘iga alohida ruxsat beriladi. Masalan, 10% limitli kassir uchun 11% chegirma rad etiladi va chek saqlanmaydi. |
| 2 | Ombor hujjatlari, qayta baholash va ko‘p mahsulotli sanoq | Dasturda 53 dona, fakt 52 dona bo‘lsa, qoralamada −1 ko‘rinadi. Tasdiqdan keyin 1 dona chiqim alohida yoziladi, shu tasdiq takrorlansa qoldiq yana kamaymaydi. |
| 3 | Katalog boshqaruvi va hisobotlar | Kategoriyani bir nechta mahsulotga biriktirish, harakatlarni sana orqali topish, tarixiy qiymat va savdo marjasini ajratish, narx yorliqlarini guruhlab chiqarish. |
| 4 | O‘lchov birliklari va tarozi | Bir SKU’da kirim 12,500 kg, savdo 0,375 kg, qaytarish 0,125 kg bo‘lsa, qoldiq 12,250 kg chiqadi. Aniqlik, narx va chop etilgan barkod tanlangan qurilmada tekshiriladi. |
| 5 | Fiskal chek va to‘lov provayderlari | Savdo bir marta yoziladi. Fiskal javob yoki to‘lov tasdig‘i kechiksa, shu savdoga bog‘lanadi. Kassir holatni ko‘radi, ikkinchi savdo yoki ikkinchi to‘lov yaratilmaydi. |

Sinov bazasida smena, nasiya, narx/MXIK, ta’minotchi, ombor, tarixiy baholash va parallel bandlar bo‘yicha jami 41 ta avtomatik test o‘tdi. Tarozi va fiskal qurilma sinovi alohida qolgan.

**ASMO’dagi joriy holat.** Lokal ASMO’da xodim hisobi, kassaga bog‘lash, chegirma va qaytarish ruxsatlari, chek va smenada xodim qaydi mavjud. Ta’minotchi kirimi va qaytarish, ko‘p mahsulotli sanoq, hisobdan chiqim va tannarxni qayta baholash qoralama sifatida saqlanadi va tasdiqda birgalikda qo‘llanadi. Kategoriyani ommaviy yangilash, mahsulot harakatlari filtri va brauzerda narx yorlig‘i andozalari qo‘shildi. Sana bo‘yicha qoldiq hisoboti saqlangan sotuv narxi va tannarx tarixini ishlatadi. Eski tannarx yozuvi mavjud bo‘lmasa, u hisobotda ko‘rsatiladi.

## Ko'rinish YesPOS darsliklari bo'yicha (2026-12-09)

34 ta darslik videosidan sahna o'zgarishi bo'yicha kadrlar olinib, kassa ilovasi (2, 8, 10-darslar) va veb panel
(1, 25-darslar va boshqalar) ko'rinishi solishtirildi. `web/pos.html` shunga moslandi, barcha element ID'lari va
mantiq (smena, nasiya, oflayn navbat, xodim huquqlari) o'zgarmadi.
- **Kassa ekrani** menyusiz, butun oynada. Chapda chek jadvali (bo'sh bo'lsa "ASMO" suv belgisi, tanlangan qator ko'k),
  kulrang tasmada "✓ Chek N" yorliqlari va "Yangi chek", qidiruv va tovarlar jadvali, pastda holat satri.
- **O'ng panel:** kassa nomi, onlayn belgisi, ⟳ sinxronlash va ☰ menyu. Undan keyin O'chirish (qizil), Cheklar va Bloklash
  tugmalari, "Klient tanlash", to'lov turlari (Click, Payme, Qarz, Naqd F6, Plastik F7, Bo'lish F8), chegirma, Summa
  va katta "To'lov (F9)" tugmasi. Tanlangan to'lov turi yashil chegarada. Bitta tur bosilsa butun summa o'shanga
  yoziladi, aralash to'lov uchun "Bo'lish" panel ustida ochiladi.
- **☰ menyu:** X-hisobot, Tranzaksiya yaratish, Smenani yopish, Z-hisobotlar, Qaytarish, Oxirgi chek, Ulgurji, BTS,
  Chekni bekor qilish, O'chirilganlar, Sozlamalar, boshqaruv bo'limlari, ekran klaviaturasi va sotuv navbati.
- **Boshqaruv bo'limlari** (Ombor, Moliya, Hisobotlar, Sozlamalar): ko'k yon menyu, yuqorida "… menyusi" yorlig'i
  va ko'k plitkali tugmalar.
- YesPOS logotipi va nomi ishlatilmadi, ASMO nomi qoldi.

## Darsliklarni ekranma-ekran qayta ko'rish va 2-bosqich (2026-12-09)

Videolardan kadrlar olinib (34 ta video, 81 ta kontakt varaq) kassa ekranlari birma-bir ko'rildi.

| Ekran (video) | YesPOS'da nima bor | ASMO'da qilindi |
|---|---|---|
| Qulf (2, 8) | Ko'k-to'q to'lqinli fon, oq karta: chapda "Parolni kiriting" + 3x4 raqam klaviaturasi, o'ngda brend rasmi; pastda katta soat va "10.01.2024, Chor" | `#login.lock-screen`: kassa, xodim logini, PIN, 1-9/C/0/⌫ klaviatura, ASMO brend paneli, Toshkent vaqtida soat va hafta kuni |
| Smena yopiq (2, 8) | Kassa xiralashadi, qulf belgisi, "Smena yopilgan. Ish boshlash uchun smena oching", ko'k "SMENA OCHISH", "Ekran qulfiga qaytish" | `#shiftBar[data-state=closed]` butun kassa ustida, boshlang'ich naqd (ixtiyoriy), "Ekran qulfiga qaytish" (`#shiftLock`) |
| Bo'sh chek (2) | O'ngda faqat holat, O'chirish/Cheklar/Bloklash, Klient tanlash; to'lov tugmalari yo'q | `#saleView:not(.has-cart)` to'lov turlari, chegirma, summa va To'lov yashiriladi |
| Tanlanganlar (2, 15) | Ko'k plitkalar: nomi, pastda chapda qoldiq, o'ngda narx; oxirida "+" plitka | `#catalogPanel[data-mode=tiles]` ("★ Tanlanganlar" filtrida), "+" barcha tovarlarga o'tadi |
| Naqd to'lov (2) | Panel ustida kichik karta: Summa / Olindi / Qaytim / To'lov | `#payCashDialog` o'ng pastda karta, Olindi maydonida summa ko'rinadi, tez kupyuralar qoldi |
| Cheklar (2) | To'liq ekran: yuqorida logo + "Chekni nomer bo'yicha qidirish", chapda summa/vaqt/raqam ro'yxati, o'ngda karta (Jami summa, printer, Qaytarish, Hodim/Vaqt/Chek №/Kassa/Klient, tovar qatorlari, Jami va to'lov turi) | `#historyDialog.checks-screen` + `showHistoryDetail()`; birinchi chek avtomatik tanlanadi |
| Qaytarish (2, 16) | Chap: asl chek, o'ng: "Qaytarish chek", "Barcha mahsulotni qaytarish", "To'lov miqdori" | Mavjud `returnDialog` ishlatiladi (Cheklar kartasidagi "Qaytarish" ochadi) |
| Klient tanlash (15) | Tugma ostida "Klient qidirish +(F2) ⟳" panel; "Mijoz yaratish": ism, +998, Telegram ID | `#customerPickDialog` o'ng tomonda panel ko'rinishida |
| Holat satri (barchasi) | ИД, Hodim, Filial, POS, Sinxronizatsiya, MXIK | POS, Hodim, Smena, Aloqa, Sinxronizatsiya |

Hali farq qiladiganlar (keyingi bosqich uchun):
- Smena sahifasi (8): to'liq ekran hisobot (Naqd to'lov, Naqd pulda qaytarishlar, Kirimlar, Xarajat, Kutilayotgan pul, har to'lov turi, Jami savdo) + "Smenani yopish" / "X-Report", yopishda "Hisobotni chop etish" tumblerli oyna. ASMO'da hozir `shiftDialog` oynasi.
- Tranzaksiya yaratish (15): Xarajat / Kirim / Inkassatsiya / Klient yorliqlari, mijoz qarzini to'lov turi bilan yopish. ASMO'da `cashDialog` va nasiyalar alohida.
- Humo, Uzum Bank, Bonus to'lov turlari va "1 USD = … so'm" kursi: ASMO serverida bunday to'lov turlari yo'q, qo'shilmadi.
- Veb-panel (app.yespos.uz): ochiq sahifalar yorliqlari (×), ro'yxat sahifalarida "Yaratish", filtrlar, yig'indi satri, rangli holat belgilari.

## Video tahlillari (`yespos_tahlil/<mavzu>/`)

Har video uchun alohida papka: `hisobot.html` (YesPOS va ASMO ekranlari yonma-yon), `screens.json`, `timeline.md`,
`transcript.srt`. Video, audio va to‘liq o‘lchamli PNG kadrlar git'ga kirmaydi. Kod o‘zgarishidan oldingi fayllar
`yespos_tahlil/backup/<mavzu>/` da.

| Papka | Video mavzusi | Holat |
|---|---|---|
| `mxik` | MXIK kiritish, Tovarlar bo‘limi | Qilindi, serverda |
| `ortacha_tannarx` | O‘rtacha tannarx, kirim hujjati | Qilindi, serverda |
| `inventarizatsiya` | Ko‘p mahsulotli inventarizatsiya hujjati | Qilindi, serverda |
| `mavjud_bolmagan` | «Sanalmagan tovarlar» hujjati | Qilindi, serverda |
| `tovar_tarixi` | Tovar harakati tarixi (video `0707 (3).mp4`) | Qilindi, 2026-12-11 17:13 da serverga ko‘chirildi |

## Tovar tarixi (2026-12-11)

YesPOS: Tovarlar → qidiruvga nom yoki shtrix-kod → qator boshidagi soat belgisi → «Tovar tarixi» sahifasi.
ASMO’da shunday qilindi:
- **↺ tugmasi** Tovarlar ro‘yxatida endi «Tovar tarixi: <nomi>» yorlig‘ini ochadi. Narx tarixi tovar kartasida qoldi.
- **Sahifa:** tepada Tovar, Ölçov va Artikul kartalari; jadval ustunlari №, Hujjat, Operatsiya turi, Kassa (YesPOS’da
  Filial), Sana, Vaqt, Oldingi, Miqdori, Keyin, Tannarxi, Narxi. Kirim qatori yashil, chiqim qizil, eskisi tepada.
  «Körsatiş / Yaşiriş» ustunlarni yashiradi (`localStorage`: `asmo-pos-history-columns`). Bir yo‘la 5000 tagacha harakat.
- **Sana oraliği:** Bugun, Keça, Şu hafta, Ötgan hafta, Ötgan 7 kun (ochilganda shu), Şu oy va Dan/Gaça maydonlari.
  YesPOS’dagi katta taqvim o‘rniga brauzer sana maydoni. Davr 366 kundan oshmaydi (server qoidasi).
- **Server:** `Inventory.movement_history` har harakatga `ref` (chek, qaytarish yoki hujjat raqami) va `price`
  (sotuvda chekdagi narx, boshqalarida o‘sha paytdagi chakana narx, `catalog_price_changes` dan) qo‘shadi.
  `GET /api/products/{id}/movements` endi `size` (1–500) qabul qiladi. Test: `bot.yespos_test` → `test_product_history_price_and_document`.
- Kod: `web/pos.html` (`#goodsHistory`, `openHistory`, `loadGoodsHistory`), `bot/inventory.py` (`_price_at`), `bot/pos.py`.

