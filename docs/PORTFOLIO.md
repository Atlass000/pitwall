# Portfolio text

Every number here is in a report in this repository. Keep the limits next to the results when you use them.

## CV, English

**PITWALL, Formula 1 analytics platform** (Python, PyTorch, FastAPI, DuckDB, React, TypeScript)
- Built a race forecasting system on 519 archived timing downloads and results since 1950, with tests that check that later laps and races do not change an earlier race forecast.
- Trained a recurrent network with attention that beat a position-and-gap baseline on 47 unseen races (log loss 0.558 against 0.788 in 2025, 0.945 against 1.066 in 2026).
- Wrote the test plan before scoring, then beat grid position as a pre-race winner forecast on 182 races from 2014 to 2022 (log loss 1.301 against 1.515). The gain over a harder baseline with recent form is smaller but clear (−0.071, 95% interval −0.128 to −0.018).
- Found and fixed a last-lap fault across data, models, server and pages, and tested the whole system on races of 44 to 150 laps.
- Built a full-field race simulator, a hybrid energy lap model and a two-dimensional CFD study with SU2, checked against NASA reference results.
- Set up CI on Linux and Windows, CodeQL, dependency audits, pinned CI tools and a release workflow with signed build provenance on GitHub.

## Özgeçmiş, Türkçe

**PITWALL, Formula 1 analiz platformu** (Python, PyTorch, FastAPI, DuckDB, React, TypeScript)
- 519 arşiv zamanlama dosyası ve 1950'den bugüne yarış sonuçları üzerinde bir tahmin sistemi kurdum. Testler, sonraki turların ve yarışların önceki bir yarış tahminini değiştirmediğini denetliyor.
- Dikkat katmanlı tekrarlayan bir sinir ağı eğittim. Ağ, daha önce görmediği 47 yarışta konum ve fark temelli modeli geçti (log kaybı 2025'te 0,788'e karşı 0,558; 2026'da 1,066'ya karşı 0,945).
- Test planını sonuçlara bakmadan önce yazdım. Yarış öncesi kazanan tahmini, 2014-2022 arasındaki 182 yarışta yalnızca grid sırasını kullanan yöntemi geçti (log kaybı 1,515'e karşı 1,301). Son formu da bilen daha güçlü bir yönteme karşı kazanç daha küçük ama belirgin (−0,071; %95 güven aralığı −0,128 ile −0,018).
- Veri, model, sunucu ve sayfalara yayılmış bir son tur hatasını bulup giderdim; bütün sistemi 44 ile 150 tur arası yarışlarda sınadım.
- Tüm sahayı kapsayan bir yarış simülatörü, hibrit enerji tur modeli ve NASA referans sonuçlarıyla karşılaştırılan iki boyutlu bir SU2 CFD çalışması geliştirdim.
- GitHub üzerinde Linux ve Windows testleri, CodeQL, bağımlılık denetimi, sabitlenmiş CI araçları ve imzalı köken kaydı üreten bir sürüm iş akışı kurdum.

## Good answers to hard interview questions

**What failed?** The title simulation only tied a one-line rule, so the rule is the default. The reinforcement learning agent lost to a fixed mid-race stop. A measured tyre curve fitted the data well but improved neither the strategy planner nor the simulator. All three are in the reports.

**How do you know there is no leakage?** Tests scramble every later lap or race and require identical inputs before the cut. Another test reverses a race's own result and checks that its features stay the same. An audit still found one leak: the title forecast counted the races left from the final calendar. It is fixed, and both scores are published.

**What was the worst bug?** The longest race stopped one lap early. Four different numbers shared one name: the planned distance, the laps run, the number of forecasts and the length of the simulation. One module now owns them, and tests run invented races of up to 150 laps through every layer.

**What did the audit find?** The race forecasts were clean, but the strategy pages looked ahead: they counted every car's laps by the leader. My own test had missed it, because it never tried a lapped car. I fixed it and kept the auditor's test.

**Does the driver fingerprint work?** In part. It tells team-mates apart in 67% of unseen races, where a coin gets 50%. After a team change the interval includes 50%, so I do not claim that it belongs to the driver.

**Why trust 2014 to 2022 but not 2025 and 2026?** The plan and settings were committed before the first was scored. The commit times are my own, so an outsider cannot prove it. The other two seasons had already been used, so later comparisons on them are labelled development.

**Is grid position a fair baseline?** It is an easy one. Against grid and form the gain is a third as large. A four-input logistic model, tried by the auditor afterwards, was not clearly worse than the final blend.

**What would you do next?** Collect tyre compounds for 2023 and 2024 and whole-race telemetry, correct the network's caution near the flag, and score everything once on 2027.

**How was it built?** With AI coding assistants. Say so, and be ready to explain the method, the tests and the results yourself.
