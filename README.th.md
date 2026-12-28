<!-- 這份是 tools/design/build_readme.py 產生的，文字在 docs/readme/text/th.json，不要直接改這裡 -->

<p align="center"><img src="docs/readme/圖/icon.webp" alt="" width="96"></p>
<h1 align="center">AI Lazy Kit</h1>
<p align="center">วาดภาพ ทำวิดีโอ ถอดเสียงเป็นข้อความ แปลงภาพเป็นข้อความ และอ่านออกเสียง ด้วยบัญชีเว็บของคุณเอง ฟรี ไม่ต้องใช้ API key</p>
<p align="center"><a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.md">繁體中文</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.zh-CN.md">简体中文</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.en.md">English</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.ja.md">日本語</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.ko.md">한국어</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.es.md">Español</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.fr.md">Français</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.de.md">Deutsch</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.pt.md">Português</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.ru.md">Русский</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.it.md">Italiano</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.vi.md">Tiếng Việt</a> · <b>ไทย</b> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.id.md">Bahasa Indonesia</a></p>
<p align="center">
  <a href="https://github.com/idea123tw/ai-lazy-kit/releases/latest"><img src="https://img.shields.io/github/v/release/idea123tw/ai-lazy-kit?color=C4502C" alt="Version"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/releases"><img src="https://img.shields.io/github/downloads/idea123tw/ai-lazy-kit/total?color=1E7770" alt="Downloads"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-2E9A58" alt="MIT License"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/releases/latest"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/stargazers"><img src="https://img.shields.io/github/stars/idea123tw/ai-lazy-kit?color=D69A00" alt="Stars"></a>
  <a href="https://ai-lazy-kit.idea123.com.tw/"><img src="https://img.shields.io/badge/website-online-6E6359" alt="Website"></a>
</p>

<p align="center"><img src="docs/readme/圖/th/hero.webp" alt="AI Lazy Kit"></p>

## เริ่มใช้ใน 3 ขั้นตอน

1. **ดาวน์โหลด** [ai-lazy-kit-windows.zip](https://github.com/idea123tw/ai-lazy-kit/releases/latest/download/ai-lazy-kit-windows.zip) คลิกขวาแล้วเลือก **แยกทั้งหมด (Extract All)** **ไม่ต้องติดตั้ง** ทุกอย่างที่ต้องใช้อยู่ข้างในแล้ว แนะนำให้วางไว้ที่ `C:\ai-lazy-kit` และเลี่ยงโฟลเดอร์ที่ OneDrive ซิงค์ (มักเป็นเดสก์ท็อปและเอกสาร)
2. **เปิด**: ดับเบิลคลิก **AI-Lazy-Kit** ในโฟลเดอร์ที่แยกออกมา ถ้าขึ้นว่า “Windows protected your PC” ให้กด **More info** → **Run anyway**
3. **เข้าสู่ระบบ**: กด **＋ เพิ่มบัญชี** ในหน้าต่าง แล้วเข้าสู่ระบบ Muse ใน Chrome ที่เปิดขึ้นมา (และ Google ถ้าต้องการใช้ Gemini) จากนั้น**ปิด Chrome หน้าต่างนั้น**

หลังจากนั้นใช้ไอคอน **AI Lazy Kit** บนเดสก์ท็อปได้เลย ต้องมี Windows 10 หรือ 11 และ Google Chrome

มีผู้ช่วย AI อยู่แล้ว (Claude Code, OpenCode…) ใช่ไหม วางประโยคนี้ให้มัน แล้วมันจะตั้งค่าให้ทั้งหมด:

```text
ช่วยดาวน์โหลด https://github.com/idea123tw/ai-lazy-kit/releases/latest/download/ai-lazy-kit.zip แล้วแยกไฟล์ไปที่ C:\ai-lazy-kit อ่าน AGENTS.md ข้างใน แล้วตั้งค่าให้ฉันด้วย คุยกับฉันเป็นภาษาไทย
```

## ทำอะไรได้บ้าง

### วาดภาพ

เขียนสิ่งที่อยากได้ เลือกรูปทรงและจำนวน ถ้ามีหลายบัญชีจะ**วาดพร้อมกัน** และแต่ละภาพจะแสดงทันทีที่เสร็จ แนบภาพอ้างอิงได้ด้วย

<p align="center"><img src="docs/readme/圖/th/draw.webp" alt="วาดภาพ" width="820"></p>

### ทำวิดีโอ

เขียนคำอธิบาย แล้วรอ 1–3 นาที ก็จะได้วิดีโอประมาณ 10 วินาทีพร้อมเสียง

<p align="center"><img src="docs/readme/圖/th/video.webp" alt="ทำวิดีโอ" width="820"></p>

### ถอดเสียงเป็นข้อความ

การประชุมสองชั่วโมงเสร็จในไม่กี่นาที พร้อมบอกว่า**ใครพูดประโยคไหน** ชื่อผิดก็คลิกแก้ได้ คำที่ฟังผิดก็เปลี่ยนทั้งเอกสารได้ในครั้งเดียว

<p align="center"><img src="docs/readme/圖/th/tr.webp" alt="ถอดเสียงเป็นข้อความ" width="820"></p>

### แปลงภาพและ PDF เป็นข้อความ

รูปถ่าย ภาพหน้าจอ และ PDF ที่สแกน จะกลายเป็น**ไฟล์ Word** และไฟล์ข้อความ ตารางยังคงคอลัมน์เดิม

<p align="center"><img src="docs/readme/圖/th/ocr.webp" alt="แปลงภาพและ PDF เป็นข้อความ" width="820"></p>

### อ่านออกเสียง

วางบทความแล้วได้ไฟล์ mp3 หนึ่งไฟล์ ข้อความยาวจะถูกแบ่งให้หลายบัญชีอ่านพร้อมกัน แล้วนำมาต่อกัน

<p align="center"><img src="docs/readme/圖/th/sp.webp" alt="อ่านออกเสียง" width="820"></p>

## หรือแค่บอก

เปิดผู้ช่วย AI ในโฟลเดอร์ของชุดนี้ แล้วบอกสิ่งที่ต้องการด้วยคำพูดธรรมดา:

- วาด 4 ภาพ: แมวส้มนอนอาบแดดริมหน้าต่าง อบอุ่นสมจริง แนวนอน
- ทำวิดีโอสุนัขชิบะวิ่งบนชายหาดตอนพระอาทิตย์ตก
- ถอดเสียง C:\recordings\weekly.m4a
- รวมใบเสร็จพวกนี้เป็นไฟล์ Word ไฟล์เดียว
- อ่านบทความนี้เป็น mp3 ช้าลงหน่อย
- แต่ละบัญชีเหลือเท่าไร

## ทำไมถึงน่าใช้

- **ไม่ต้องใช้ API key ไม่ต้องเขียนโปรแกรม**: แค่เข้าสู่ระบบด้วยบัญชีเว็บที่มีอยู่แล้ว
- **ไม่ยุ่งกับ Chrome ที่คุณใช้ประจำ**: ใช้ Chrome แยกต่างหากสำหรับ AI และไม่เคยขอให้คัดลอก cookie
- **ใช้หลายบัญชีสลับกัน**: บัญชีหนึ่งหมดก็เปลี่ยนไปบัญชีถัดไป และเห็นว่าแต่ละบัญชีเหลือเท่าไร
- **อัปเดตเอง**: ลองเวอร์ชันใหม่ก่อน และเปลี่ยนเมื่อใช้งานได้จริงเท่านั้น
- **ใช้จากโปรเจกต์อื่นได้**: ผู้ช่วย AI ในโปรเจกต์อื่นก็เรียกใช้ได้ และภาพจะแยกโฟลเดอร์ตามโปรเจกต์
- **14 ภาษา**: หน้าต่างใช้ภาษาเดียวกับ Windows และเปลี่ยนได้ที่มุมขวาบน ส่วนหน้าจอติดตั้งและ “รายละเอียด” เป็นภาษาจีนตัวเต็ม

## รายละเอียดเพิ่มเติม

- [คู่มือการใช้งาน (ภาษาอังกฤษ)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/guide.en.md): ติดตั้งทีละขั้น วิธีใช้แต่ละความสามารถ การใช้จากโปรเจกต์อื่น
- [คำถามที่พบบ่อย (ภาษาอังกฤษ)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/faq.en.md): ข้อความแปลก ๆ ปัญหาการเข้าสู่ระบบหรือการติดตั้ง
- [มีอะไรใหม่](https://github.com/idea123tw/ai-lazy-kit/blob/main/CHANGELOG.en.md): สิ่งที่เปลี่ยนในแต่ละเวอร์ชัน (ภาษาอังกฤษ)
- [หลักการทำงาน (ภาษาอังกฤษ)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/how-it-works.en.md): แต่ละโปรแกรมทำอะไร ทำไมต้องแยก Chrome และมีความเสี่ยงอะไร
- [ความเป็นส่วนตัวและการลงลายเซ็นโค้ด (Code signing policy)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/code-signing.md) (ภาษาอังกฤษ): โปรแกรมเชื่อมต่อกับที่ใดบ้าง และไฟล์โปรแกรมสร้างขึ้นอย่างไร

## ช่วยกันทำให้ดีขึ้น

เจอปัญหา อยากได้ความสามารถใหม่ หรือคำแปลฟังแปลก ๆ [เปิด issue](https://github.com/idea123tw/ai-lazy-kit/issues) ได้เลย ถ้าชอบก็กด ⭐ และแบ่งปันให้เพื่อนด้วย

## สัญญาอนุญาตและข้อควรระวัง

**นี่ไม่ใช่เครื่องมือทางการของ Muse หรือ Google** ชุดนี้ใช้เครื่องมือโอเพนซอร์สของชุมชน ([muse-cli](https://github.com/nikships/muse-cli), gemini-webapi, notebooklm-py) ที่เชื่อมต่อแบบเดียวกับเว็บไซต์ แพลตฟอร์มอาจถือว่าผิดข้อกำหนดและจำกัดบัญชีของคุณ โปรดประเมินความเสี่ยงเอง และอย่าใช้บัญชีที่สำคัญที่สุด

ชุดนี้ใช้[สัญญาอนุญาต MIT](https://github.com/idea123tw/ai-lazy-kit/blob/main/LICENSE) © 2026 創意123
