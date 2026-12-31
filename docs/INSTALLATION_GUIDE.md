# Kurulum kılavuzu / Installation guide

## Türkçe

**Gerekenler:** Windows 10 veya 11, 64 bit Python 3.12 ya da 3.13 ([python.org](https://www.python.org/downloads/)), 4 GB boş disk, internet. Yönetici hakkı gerekmez.

1. ZIP dosyasını kısa bir klasöre açın, örneğin `C:\Pitwall`. OneDrive içine koymayın.
2. Eski `local` klasörünüz varsa bu klasöre kopyalayın. SETUP eski tabloları indirilen dosyalardan yeniden kurar ve öncekini `local\backups` içinde saklar. Yoksa yarış sayfaları kapalı kalır, diğer sayfalar çalışır.
3. `SETUP.cmd` dosyasına çift tıklayın. Yaklaşık 1 GB indirir. Yarıda kalırsa yeniden çalıştırın, biten adımları atlar.
4. `START.cmd` dosyasına çift tıklayın. Tarayıcıda http://127.0.0.1:8765/ açılır.
5. Kapatmak için `STOP.cmd` dosyasını çalıştırın veya START penceresini kapatın.

| Dosya | Ne yapar |
|---|---|
| `SYSTEM_CHECK` | Bilgisayarı, paketleri, veriyi ve portu gösterir. Hiçbir şeyi değiştirmez |
| `NEXT_RACE` | Sıradaki yarış için takvimi, sonuçları, havayı ve haberleri toplar, tahmini başlangıçtan önce kilitler |
| `RACE_DAY` | Yarış günü sayfasını açar. Eski bir yarışı kayıttan oynatır. Canlı veri için OpenF1'in ücretli erişimi gerekir |
| `UPDATE_DATA`, `DOWNLOAD_TELEMETRY` | Eksik veriyi ve boyutunu gösterir, sorar, sonra indirir. `COLLECT`, UPDATE_DATA ile aynıdır |
| `VERIFY_DATA` | İndirilen dosyaları kontrol toplamlarıyla karşılaştırır |
| `TRAIN_MODELS` | Bilgisayarınızda deneme amaçlı bir ağ eğitir. Panelin modeli değişmez. Baştan başlamak için `TRAIN_MODELS.cmd --fresh` |
| `RUN_TESTS`, `RUN_ENDURANCE_TESTS`, `RUN_BENCHMARKS` | Testler, uzun yarış testleri, hız ve bellek ölçümü |
| `BACKUP` | Veriyi ve modelleri `local\backups` içine yedekler. Geri yükleme: `BACKUP.cmd restore DOSYA` |
| `EXPORT_RELEASE` | Yayın ZIP dosyasını oluşturur ve sınar |

**Ekran kartı (isteğe bağlı).** NVIDIA kartıyla eğitim için `SETUP.cmd gpu` çalıştırın, yaklaşık 3 GB indirir. RTX 4060 Laptop kartta denendi (31 Aralık 2026). Olmazsa [pytorch.org](https://pytorch.org/get-started/locally/) sayfasındaki komutu `.venv\Scripts\python.exe -m` ile başlatarak kullanın.

**Sorun olursa**
- "Python bulunamadı": Python'u kurun, dosyayı yeniden açın.
- "Pitwall açık": Veri işlemlerinden önce `STOP.cmd` çalıştırın.
- Windows "bilgisayarınızı korudu" derse: Dosyayı güvendiğiniz bir yerden aldıysanız "Ek bilgi" ve "Yine de çalıştır" seçin.
- Çıkış kodları: 0 tamam, 1 hata, 2 onaylanmadı veya yanlış seçenek, 3 erken durdu (yeniden çalıştırın), 130 siz durdurdunuz.
- Bütün kayıtlar `local\logs` klasöründedir. Yardım isterken son dosyayı gönderin.

## English

**You need** Windows 10 or 11, 64-bit Python 3.12 or 3.13 ([python.org](https://www.python.org/downloads/)), 4 GB of free disk space and internet. No administrator rights.

1. Unpack the ZIP into a short path such as `C:\Pitwall`, not into OneDrive.
2. Copy your earlier `local` folder into it if you have one. SETUP makes the tables again from the downloads and keeps the earlier ones in `local\backups`. Without it the race pages stay closed and all other pages work.
3. Double-click `SETUP.cmd`. It downloads about 1 GB. After an interruption run it again: finished steps are skipped.
4. Double-click `START.cmd`. The browser opens http://127.0.0.1:8765/
5. Run `STOP.cmd` or close the START window to end it.

The table above lists the other files. `UPDATE_DATA` and `DOWNLOAD_TELEMETRY` show the size and ask first. `TRAIN_MODELS` trains an experiment and never replaces the dashboard's model. `BACKUP.cmd restore FILE` restores a backup and keeps what was there. Logs are in `local\logs`. Exit codes: 0 done, 1 failed, 2 not agreed or wrong option, 3 stopped early (run it again), 130 stopped by you.

**Graphics card, optional.** `SETUP.cmd gpu` installs the NVIDIA build of PyTorch, about 3 GB. It was tried on an RTX 4060 Laptop on 31 December 2026. If it fails, use the command from [pytorch.org](https://pytorch.org/get-started/locally/) with `.venv\Scripts\python.exe -m` in front.

**Linux and macOS:** `python -m pitwall.launcher setup`, then `start` and `stop`. **Docker:** `docker compose up --build`, with your `local` folder next to the file.

**Status:** the Python part of these files is tested, also in a folder with spaces and Turkish letters. The `.cmd` files themselves have not run on Windows yet. A CI job on GitHub is ready to do that.
