# บันทึกโครงสร้างฐาน HOSxP ที่ LR dashboard ใช้ (นับ/คอลัมน์เท่านั้น — ไม่มีข้อมูลรายคน)

ตรวจเมื่อ 2026-11-12 ผ่าน `hosdb` แบบอ่านอย่างเดียว

| ตาราง | ใช้ทำอะไร | คอลัมน์ที่ใช้ |
|---|---|---|
| `ipt_pregnancy` | แม่ 1 แถว = 1 AN | `an`, `labor_date`, `twin_child_count`, `abort` (NULL ทั้งตาราง), `pregnancy_abort_type_id`, `deliver_type` |
| `ipt_labour` | ผูก `an` กับ `ipt_labour_id` | `ipt_labour_id`, `an` |
| `ipt_labour_infant` | ทารก | `ipt_labour_id`, `birth_date`, `birth_weight`, `apgar_score_min1/5`, `infant_dchstts`, `infant_delivery_type_id` (BBA = '3'), `labor_ba_id`, `infant_icd10`, `infant_an` |
| `ipt_newborn` | สถานะทารกที่มี AN | `an` (= `infant_an`), `dead` |
| `ipt` | วันจำหน่าย | `an`, `dchdate` |
| `iptdiag` / `iptoprt` | Dx / หัตถการ | `an`, `icd10` / `icd9` |
| `ipt_labour_lab` | ผลแล็บตอนคลอด | `ipt_labour_id`, `lab_id`, `lab_value` (text อิสระ) |
| `labour_lab` | master แล็บ | `lab_id` 1 = VDRL, 2 = Anti HIV, 3 = HBsAg · `lab_name` |
| `referout` | ส่งต่อ | `refer_date`, `pdx`, `vn` (ผูกกับ AN หรือไม่ — ยังไม่ยืนยัน) |

## ผลตรวจกับฐานจริง (ปีงบ 2565–2569)

- แถวใน `ipt_pregnancy` = 102/86/95/72/78 · แม่ที่มีทารกใน `ipt_labour_infant` = 92/85/92/72/78 · `abort` เป็น NULL ทั้งหมด
  → "จำนวนคลอด" ต้องกรองแถวที่ไม่ใช่การคลอด (แท้ง/ไม่คลอด) ด้วยวิธีอื่น (Task 6)
- `infant_delivery_type_id`: '1' ×407, '3' ×8, '2' ×1, ว่าง ×4 → '3' (BBA ตาม ANC) พบ 8 ราย ใน 5 ปี
- `infant_dchstts`: '05' ×414, '04' ×5, '03' ×1 · ไม่มี '08'/'09' และ `ipt_newborn.dead='Y'` = 0 ราย
- ผล `ipt_labour_lab.lab_value` พิมพ์มือ: `NR`, `neg`, `Neg`, `Negative`, `-ve`, `Non reactive` และมีตัวอักษรขยะนำหน้า `NR` บางราย
  → `classify_result` ต้องทนต่อรูปแบบเหล่านี้ (Task 3)
- `referout.pdx` ขึ้นต้น O = 59–84 ราย/ปี — มากกว่าจำนวนคลอดจึงรวมการส่งต่อ ANC/OPD ด้วย (Task 6 ต้องจำกัดเฉพาะส่งต่อจาก LR)
- Amphetamine: ไม่มีใน `ipt_labour_lab` → ต้องหาจาก `lab_order` (Task 6) จนกว่าจะพบ แสดง "ไม่มีข้อมูล"

## แถว 9–13 ตลอดการตั้งครรภ์ (2026-11-12 · ตามวิธีของ ANC dashboard)

- `lab_head.hn` + `lab_head.order_date` ภายใน [วันคลอด − 300, วันคลอด + 7] จับ lab_order ของมารดาได้ครอบคลุมทุกปี (ผลตอนรับไว้คลอดผูกกับ AN ได้เฉพาะปีหลัง ๆ) — รหัสเลือกจากชื่อ `lab_items`: ซิฟิลิส 365/366/2156 · HIV 361/362/363/1978/2050/2158 · HBsAg 355/2244 · Methamphetamine 139/590/2104 (+ 1992 Urine Amphetamine)
- ผลบวกครั้งใดก็ได้ = บวก (รวมผลตลอดการตั้งครรภ์ ไม่ใช่เฉพาะตอนคลอด)
- แบบคัดกรองครรภ์เสี่ยง: `person_anc_classifying_item_id` 17 = "ติดยาเสพติด ติดสุรา" · จับคู่ `person_anc` ด้วย HN (person → patient) + ช่วงตั้งครรภ์ได้ 46–92 มารดา/ปี · ไม่มีรายการบุหรี่ในแบบฟอร์มนี้

## ผลยืนยันรอบ Task 6 (2026-11-12)

- แถวใน `ipt_pregnancy` ที่ไม่ใช่การคลอด (102 → 92 ในปีงบ 2565) ไม่มีทารก ไม่มี Dx O80–O84/Z37 → กรองด้วย "หลักฐานการคลอด" (`queries.DELIVERED`) ตรงกับ `ipt_labour_infant` ครบ 5 ปี
- `ward` 02 = ตึกห้องคลอด (191 admission/ปี รวมหลังคลอด/ทารก/รอคลอด) — **ไม่ใช้**นับคลอด เพราะปนผู้ป่วยหลายประเภท
- `referout.vn` = AN สำหรับผู้ป่วยใน · refer ที่ผูกกับ AN ของหอห้องคลอด 41 ราย/ปี แต่ 18 รายเป็นทารก (pdx Z38/P..) · refer ของมารดา (AN ใน `ipt_pregnancy`) ที่ยังไม่คลอด = 18–21 ราย/ปี
- `dchstts` master: 01 Complete Recovery · 02 Improved · 03 Not Improved · 04 Normal Delivery · 05 Un-Delivery · 06/07 Normal Child Discharged · 08 Dead Still Birth · 09 Dead
- Amphetamine: `lab_items_code` 139 Methamphetamine · 590 (Confirm) · 2104 (ฟรี) · 1992 Urine Amphetamine · `lab_head.vn = AN` ใช้ได้
- ไม่พบแหล่งสุรา/บุหรี่ของมารดาในฐาน

## คอลัมน์ GA / TBL ในหน้ารายชื่อ (2026-12-11 · นับเท่านั้น)

- `ipt_pregnancy.ga` = อายุครรภ์ตอนคลอด (สัปดาห์) — ปีงบ 2569 ใส่ 76/78 ราย และตรงกับ (วันคลอด − LMP) ± 1 สัปดาห์ · **ไม่ใช้** `ipt_labour.ga` (ค่าเป็นอายุครรภ์ตอนฝากครรภ์ ไม่ตรงกับตอนคลอด) · `ga_day` ว่างทั้งหมด
- TBL (เลือดที่เสียรวม, ml): `labor.placenta_bloodloss` ใส่ 78/78 ราย (100–899) · แบบบันทึกห้องคลอด KIPS (`kips_lr_labour_record.blood_loss_cc`) เพิ่งเริ่มใช้ มีไม่กี่แถว จึงใช้เป็นค่าหลักเมื่อมี
- Apgar 1/5 นาที + น้ำหนักทารก: `ipt_labour_infant` (ใช้อยู่แล้ว) — ปีงบ 2569 ใส่ครบ 79/79 ทารก

## ผลตรวจความถูกต้อง (2026-12-24 · นับเท่านั้น)

- มีการคลอดที่มีทารก + Dx O80/Z37 + แถว `labor` แต่ไม่มีแถวใน `ipt_pregnancy` → `queries.BIRTHS` รวมให้ · ที่มีเฉพาะ Dx O80 ไม่มีทารก/labor ไม่นับ
- `labor_ba`: 1 = ไม่มีภาวะ Birth Asphyxia · 2 = มีภาวะ (ปัจจุบันว่างทุกแถว) · `infant_an` ว่างทั้งหมด → `ipt_newborn.dead` และวันจำหน่ายทารกจับคู่ไม่ได้ ตัวเลขเด็กตาย 0–7 วันจึงอาศัย `infant_dchstts` และจะเป็น 0 เสมอถ้าไม่มี `infant_an`
- จำนวนตาม GA < 37 ไม่ตรงกับ Dx O60 และจำนวนตาม TBL ≥ 500 ไม่ตรงกับ Dx O72 ในหลายปีงบ → แสดงคู่กัน (ไม่ลงตัวเลขรายปีในเอกสารสาธารณะ ดูได้ที่ /check ใน รพ.)
- `referout` มีแถวซ้ำต่อ AN ได้ → นับ 1 AN ครั้งเดียว
