# Ombor qoldig'ini Excel orqali kiritish

Skript: `bot/ombor_import.py` (testlar: `bot/ombor_import_test.py`). Har qator `inventory.receive` kirimi bo'lib
yoziladi: qoldiq qo'shiladi, kelish narxi o'rtacha tannarxga kiradi, kunlik hisobotning «Kirimlar» bo'limida ko'rinadi.

## Mijoz uchun
1. Excel shablonni oching (`ombor-shablon.xlsx`). Har faol mahsulot bitta qatorda, katalog raqami bo'yicha.
2. Faqat **sariq** ustunlarni to'ldiring:
   - **Kirim miqdori**: omborga qo'shiladigan dona. Bo'sh qolgan qator o'zgarmaydi.
   - **Kelish narxi (1 dona)**: siz to'lagan narx, so'mda. Bo'sh bo'lsa ham kirim yoziladi, lekin foyda hisoblanmaydi.
3. Qatorlarni o'chirmang, boshqa ustunlarni va «Shablon» varag'ini o'zgartirmang.
4. Faylni AI'ga bering.

## AI uchun
```powershell
scp ombor-shablon.xlsx asmo@192.168.100.12:
ssh asmo@192.168.100.12 'cd ~/asmo/agent && docker compose cp ~/ombor-shablon.xlsx agent:/data/ombor-import.xlsx'
ssh asmo@192.168.100.12 'cd ~/asmo/agent && docker compose exec -T agent python -m bot.ombor_import --tekshir /data/ombor-import.xlsx'
```
1. `--tekshir` hech narsa yozmaydi: xatolarni (❌) va ogohlantirishlarni (⚠️) mijozga ko'rsating. Xato bo'lsa
   fayl umuman yuklanmaydi.
2. Mijoz tasdiqlagach, bazaning zaxirasini oling (README), keyin `--yukla`.
3. Yangi shablon (joriy qoldiq bilan): `python -m bot.ombor_import --shablon /data/ombor-shablon.xlsx`, so'ng
   `docker compose cp agent:/data/ombor-shablon.xlsx .` bilan oling.

**Ikki marta yuklash xavfsiz:** har kirim `xlsx:<shablon raqami>:<mahsulot id>` bilan yoziladi. Shu faylni qayta
yuklasangiz, avval yozilganlar o'tkazib yuboriladi. Bir shablondagi mahsulot miqdori keyin o'zgartirilsa, u yozilmaydi
va xato chiqadi: farqni kassadagi «Ombor sanog'i» bilan to'g'rilang. Keyingi tovar kelganda yangi shablon oling.
