# Portfolio text

Every number here is in a report in this repository. Keep the limits next to the results when you use them.

## CV, English

**PITWALL, Formula 1 analytics platform** (Python, PyTorch, FastAPI, DuckDB, React, TypeScript)
- Built a race forecasting system on 519 archived timing downloads and results since 1950, with tests that prove no later lap or race can influence an earlier forecast.
- Trained a recurrent network with attention that beat a position-and-gap baseline on 47 unseen races (log loss 0.558 against 0.788 in 2025, 0.945 against 1.066 in 2026).
- Wrote the test plan before scoring, then beat grid position as a pre-race winner forecast on 182 races from 2014 to 2022 (1.301 against 1.515, 95% interval of the difference −0.356 to −0.091).
- Built a full-field race simulator, a hybrid energy lap model and a two-dimensional CFD study with SU2, checked against NASA reference results.
- Set up CI on Linux and Windows, CodeQL, dependency audits, pinned builds and signed releases on GitHub.

## Özgeçmiş, Türkçe

**PITWALL, Formula 1 analiz platformu** (Python, PyTorch, FastAPI, DuckDB, React, TypeScript)
- 519 arşiv zamanlama dosyası ve 1950'den bugüne yarış sonuçları üzerinde bir tahmin sistemi kurdum. Testler, sonraki hiçbir turun veya yarışın önceki bir tahmini etkileyemediğini kanıtlıyor.
- Dikkat katmanlı tekrarlayan bir sinir ağı eğittim. Ağ, daha önce görmediği 47 yarışta konum ve fark temelli modeli geçti (log kaybı 2025'te 0,788'e karşı 0,558; 2026'da 1,066'ya karşı 0,945).
- Test planını sonuçlara bakmadan önce yazdım. Yarış öncesi kazanan tahmini, 2014-2022 arasındaki 182 yarışta yalnızca grid sırasını kullanan yöntemi geçti (1,515'e karşı 1,301; farkın %95 güven aralığı −0,356 ile −0,091).
- Tüm sahayı kapsayan bir yarış simülatörü, hibrit enerji tur modeli ve NASA referans sonuçlarıyla karşılaştırılan iki boyutlu bir SU2 CFD çalışması geliştirdim.
- GitHub üzerinde Linux ve Windows testleri, CodeQL, bağımlılık denetimi, sabitlenmiş derlemeler ve imzalı sürümler kurdum.

## Good answers to hard interview questions

**What failed?** The title simulation only tied a one-line rule, so the rule is the default. The reinforcement learning agent lost to a fixed mid-race stop. A measured tyre curve fitted the data well but improved neither the strategy planner nor the simulator. All three are in the reports.

**How do you know there is no leakage?** Tests scramble every later lap or race and require identical inputs before the cut. Another test reverses a race's own result and checks that its features stay the same.

**Why trust 2014 to 2022 but not 2025 and 2026?** The plan and settings were committed before the first was scored. The other two seasons had already been used, so later comparisons on them are labelled development.

**What would you do next?** Collect tyre compounds for 2023 and 2024, and let rivals in the simulator react to a stop.

**How was it built?** With AI coding assistants. Say so, and be ready to explain the method, the tests and the results yourself.
