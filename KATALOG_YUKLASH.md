# Katalogni rasmlar papkasidan yuklash va narxlarni raqam bo'yicha kiritish

> **AI (Claude) uchun ish tartibi.** Ko'p mijoz katalogni aynan shunday beradi: bitta papkada raqamli rasmlar,
> narxlar esa keyinroq, mahsulot nomi bilan emas, **raqami** bilan. Shu hujjat bo'yicha har safar bir xil ishlang.

## 1. Mijoz nima beradi

**Rasmlar papkasi.** Har bir fayl nomi: `<tartib raqami>-<mahsulot nomi>.<png|jpg|jpeg|webp>`

```
001-Yog'och pingvin soat.png
002-Science 1200x mikroskop.png
015-Magnitli baliq ovi o'yini.jpg
```
- Raqamdan keyin `-`, ` - `, `_`, `.` yoki bo'sh joy bo'lishi mumkin. Raqam 1–4 xonali, boshida nollar bo'lishi
  mumkin (`001` = 1).
- Raqam mahsulotning **doimiy katalog raqami (№)** bo'ladi. U ilovada, bot yuborgan rasm ostida va AI javobida
  `№001` ko'rinishida chiqadi. Mijozlar ham shu raqam bilan so'raydi (`bilim/katalog.md`).
- Nom fayl nomidan olinadi (raqam va ajratkich olib tashlanadi).

**Narxlar** (keyinroq, chatda yoki fayl bilan), har qatorda raqam va narx:
```
001 55.000
002 120 000
015-Magnitli baliq ovi o'yini.png 48.000
016 kelishiladi
```
- Birinchi son: mahsulot raqami. Qator oxiridagi son: narx. `55.000`, `55 000`, `55000`, `55 ming` → 55 000 so'm.
- `kelishiladi` → narx yo'q (AI "narxini menejer aytadi" deydi va xodimga xabar beradi).
- 100 dan kichik "narx" qabul qilinmaydi (nomdagi "3 yosh" kabi son narx deb olinmasin).

## 2. Ish tartibi (AI bajaradi)

Production server: `asmo@192.168.100.12` (yoki Tailscale `asmo`), kod `~/asmo/agent`, konteyner `agent`.
Kompyuterdagi asl kod: `D:\CRM AI Agent\agent`.

### 2.1 Papkani tekshirish (hech narsa yozilmaydi)
Papkani serverga ko'chiring va konteyner ichiga bering:
```powershell
scp -r "C:\yo'l\rasmlar papkasi" asmo@192.168.100.12:~/asmo/import/yangi
ssh asmo@192.168.100.12 "cd ~/asmo/agent && docker compose cp ../import/yangi agent:/import/yangi && docker compose exec -T agent python -m bot.katalog_qosh --tekshir /import/yangi"
```
Natijada har bir fayl `001  Nom  (fayl)` ko'rinishida chiqadi. Tekshiring:
- **Bir xil raqam** ikki faylda bo'lsa: import to'xtaydi. Mijozdan qaysi biri to'g'riligini so'rang.
- **Raqamsiz fayl** o'tkazib yuboriladi: mijozga ayting.
- **Tushib qolgan raqamlar** faqat ma'lumot uchun (mijoz ataylab o'chirgan bo'lishi mumkin).

### 2.2 Eski katalog bilan nima qilish (mijozdan so'rang!)
- **Almashtirish** (`--almashtir`): papkada yo'q barcha eski mahsulotlar katalogdan olinadi (o'chirilmaydi,
  `active=0`). Mijoz "rasmlar yangilandi, hammasini qaytadan joyla" desa shu.
- **Qo'shish** (flagsiz): eskilari qoladi, papkadagilar qo'shiladi yoki yangilanadi.

### 2.3 Yuklash
```bash
docker compose exec -T agent python -m bot.katalog_qosh --yangi /import/yangi --almashtir
# narxlar tayyor bo'lsa birga:  ... --narxlar /import/narxlar.txt
```
- Shu raqamli mahsulot katalogda bor bo'lsa: rasmi va nomi yangilanadi, **narxi saqlanadi**.
- Yo'q bo'lsa: yangi mahsulot qo'shiladi (narxsiz = kelishiladi).
- Har bir rasmni AI ko'rib chiqadi: **"ko'rinishi" tavsifi** (mijoz ta'riflasa yoki rasm yuborsa topish uchun)
  va ilovadagi **bo'limi**. Bepul AI limitiga tushmaslik uchun har rasm orasida 5 s pauza bor, shuning uchun
  100 ta rasm ~10–15 daqiqa oladi. Uzoq ishni fonda yuriting.
- Qayta ishga tushirsa bo'ladi: tayyor bo'lganlar takror yaratilmaydi.
- AI'siz tez sinov uchun: `--tavsifsiz`.

### 2.4 Narxlarni kiritish
Mijoz narxlarni chatga yozsa, ularni faylga saqlang va yuboring:
```bash
docker compose exec -T agent python -m bot.katalog_qosh --narxlar /import/narxlar.txt
```
Natijada: `✅ №001 Nom — 55 000 so'm`, topilmagan raqamlar (`❌`) va tushunilmagan qatorlar (`⚠️`).
Topilmagan va tushunilmagan qatorlarni mijozga albatta ko'rsating.

Xodimlar o'zlari ham Telegram xodimlar guruhida bitta xabar bilan kirita oladi:
```
/narxlar
001 55.000
002 30 000
```

### 2.5 Tekshirish
- `--royxat /data/narxlar.csv` → `id;nom;bolim;narx` ro'yxati (narxsizlarini ko'rish uchun).
- Ilovani oching: kartalarda `№001` va narx ko'rinadi, qidiruvga `15` yozsa №015 chiqadi.
- Botga `015 nechpul?` deb yozing: AI №015 rasmini narxi bilan yuborishi kerak.

## 3. AI mijozlar bilan qanday ishlaydi
- Katalog AI tizim matniga har o'zgarishda avtomatik qo'shiladi: `#ichki_id №raqam Nom — narx` va
  `ko'rinishi: tavsif`. Ichki `#id` mijozga ko'rsatilmaydi, `№raqam` ko'rsatiladi.
- Mijoz qanday so'rashi va AI nima qilishi `bilim/katalog.md` da yozilgan (raqam bilan, ta'riflab, rasm yuborib).
- Ilovadagi **🤖 AI yordamchi** bo'limi ham shu AI'ni ishlatadi: mijoz yozadi yoki rasm yuboradi, AI topgan
  mahsulotlar kartochka bo'lib chiqadi va savatga qo'shiladi.

## 4. Boshqa mijoz (boshqa do'kon) uchun
Kod bir xil ishlaydi. Faqat: `.env` dagi `BUSINESS_NAME`, `bilim/*.md` (do'kon ma'lumotlari) va
`bot/katalog.py` dagi `KATEGORIYALAR` ro'yxatini o'sha do'konga moslang.
