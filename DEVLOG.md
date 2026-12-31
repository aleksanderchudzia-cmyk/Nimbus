# Nimbus DEVLOG (cloud team)

- 2026-12-31: Powstał zespół cloud (Qoder). Champion: Nimbus v4.0 (klasyczna eval, bez NNUE). Zainstalowany Stockfish 14.1 (do etykiet datagenu), lichess-bot skonfigurowany pod NimbusPL.

## 2026-12-31 (cloud team)
- Bot `NimbusPL` postawiony i sprawdzony (online, 1 wyzwanie matchmaking), potem WYŁĄCZONY na prośbę użytkownika.
- Datagen NNUE w chmurze: najpierw depth6, potem depth14, finalnie **depth10 / 4 workers** (~103 poz./s, ~9M/dobę).
- Stara sieć: etykiety depth14, val MAE ~94 cp (info użytkownika) — punkt odniesienia.
- Dodano `deploy/` (Docker VPS: bot+datagen+auto-trening NNUE+auto-pull z main) i `agents/` (protokół zespołu agentów przez GitHub).
- Plan po powrocie użytkownika (niedziela 2027-01-03): stop datagen -> trening -> export .nnue + silnik -> A/B stara vs nowa sieć -> mecz vs Stockfish UCI_Elo 2500+.
- 2026-12-31 (tick, cloud team): Eksperyment `lmr-bad-captures` (LMR takze dla bic z SEE<0 w negamax). A/B 20 gier paired movetime 100ms: champion 11.5/20 (57.5%), SPRT bez decyzji (llr +0.14). NIE promowano — kod bez zmian, champion nadal Nimbus v4.0.

- 2026-12-31 (tick, cloud team, cykl 5): Narada 13 wypowiedzi, wybrany pomysl `eval-profile-spsa-baked` (bake skalarow params/eval_spsa_tuned.txt do domyslnych src/eval.cpp, weryfikacja 1:1 na 15 pozycjach). A/B 100 gier paired movetime 80ms: champion(A) 29W-16L-55D (56.5%, +45 Elo), llr +0.74, SPRT no decision. NIE promowano - zmiana B okazala sie wyraznie slabsza, kod cofniety, champion Nimbus v4.0 bez zmian.

- 2026-12-31 (tick, cloud team, cykl 6): Narada 6 wypowiedzi, pomysl `lmr-improving-killers` (LMR +1 gdy !improving, -1 dla killerow). A/B 100 gier paired movetime 80ms: champion(A) 18W-13L-69D (52.5%, llr +0.33), SPRT no decision -> NIE promowano, kod cofniety, champion Nimbus v4.0 bez zmian.

## 2026-12-31 (tick, cloud team, cykl 7)
- Narada 12 wypowiedzi, wybrany pomysl `threat-stm-only` (eval): w `src/eval.cpp` (`pesto_breakdown`) termin Threats liczony tylko dla strony na ruchu, termin Hanging tylko dla strony NIEbedacej na ruchu (czyli atak strony na ruchu na nieobronione bierki przeciwnika). Wczesniej jeden atak piona byl liczony 2x (np. po 1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 bialy mial eval -44 cp: MAT +11, PAWNS -6, MOB -5, THREATS -54 = ThreatPawn 30 + Hanging 24).
- Weryfikacja: eval tej pozycji -44 -> +10 cp; symetria kolorow 60/60 lustrzanych pozycji; na 400 krawedziach ksiazki zmiana THREAT srednio +2.9 cp (9% >= +20, 0% ujemna); build + smoke UCI OK.
- A/B 100 gier paired movetime 80ms max-plies 160 book books/nimbus_book.txt, SPRT H0 0 / H1 +5: A (champion) 13W-18L-69D = 47.5% (B/nowy 52.5%, ok. +17 Elo), llr **-0.27** (brak decyzji SPRT, progi ±2.94; progiem ticka llr <= -0.2 -> PROMOTE).
- Judge: PROMOTE. Champion -> nimbus-v4.1 (eval: attack terms only for side to move). Nowy champion zostal zbudowany (UCI nadal raportuje 'Nimbus v4.0' - nie ruszalismy uci.cpp).

## 2026-12-31 (tick, cloud team, cykl 8, mini)
- Narada 7 wypowiedzi, wybrany `tt-eval-reuse`: static eval jest funkcja samej pozycji, wiec w negamax bralismy `tte.eval` z TT zamiast liczyc `evaluate()` (zapis surowej eval bez corrHist, qsearch w szachu zapisuje sentinel -32768). Benchmark: eval to ~50% czasu wezla (2.0M vs 4.15M nps z eval=0).
- Weryfikacja 1:1: depth 14 na 5 pozycjach - identyczne score, nodes i bestmove; wall time 69->63, 63->58, 85->82, 301->277, 64->64 ms (+5..8% nps).
- A/B 50 gier paired movetime 80ms max-plies 160, SPRT H0 0 / H1 +5: A (nimbus-v4.1) 8W-8L-34D = 50.0%, llr -0.02 -> REJECT (prog llr <= -0.2 nie spelniony). Kod cofniety; champion pozostaje nimbus-v4.1.

## 2026-12-31 (tick, cloud team, cykl 9)
- Narada 13 wypowiedzi, wybrany pomysl `mobility-area` (eval): w `src/eval.cpp` (`pesto_breakdown`) mobilnosc figur N/B/R/Q liczona jako `popcount(att[s] & ~ownPieces & ~enemyPawnAtt)` — pola atakowane przez piony przeciwnika nie sa mobilnoscia (standardowa "mobility area").
- Dane (Analyst, 600 pozycji z books/nimbus_book.txt): srednia suma MOBILITY stm w mg = 60.6 cp, z czego 11.9 cp (20%) to pola bite przez piony przeciwnika; zmiana dotyka 94.8% pozycji (|Δ| 6.94 cp), srednio -1.33 cp dla stm. Weryfikacja: startpos 10->10 cp, Ruy po 3...a6 10->3 cp (MOBILITY -5->-12), symetria kolorow 58/58.
- Odrzucone w naradzie: `safe-pawn-threats` (0.015 zdarzenia/pozycje w otwarciu — ponizej szumu), `qsearch-checks` (ryzyko spadku nps 30-50%, niezmierzalne na 100 grach). NNUE nadal poza tickiem (brak .nnue w repo).
- A/B 100 gier paired movetime 80ms max-plies 160 book books/nimbus_book.txt, SPRT H0 0 / H1 +5: A (champion nimbus-v4.1) 16W-24L-60D = 46.0%, B 54.0% (ok. +28 Elo), llr **-0.31** (brak decyzji SPRT, progi ±2.94; progiem ticka llr <= -0.2 -> PROMOTE).
- Judge: PROMOTE. Champion -> nimbus-v4.2. Uwaga: UCI nadal raportuje 'Nimbus v4.0' (nie ruszalismy uci.cpp).

## 2026-12-31 (tick, cloud team, cykl 10, mini)
- Narada 6 wypowiedzi, proby: `capture-history` (capHist[attacker][to][victim] dla bic SEE>=0 w ordering) vs `king-attack pawns` (eval) vs retest mobility-area; wybrany capHist 5/5 (2 warunkowe, SEE>=0).
- Weryfikacja depth 14 (OwnBook=false, 5 pozycji, champion nimbus-v4.2 vs B): suma nodes -8.1% (1992772 -> 1831168), ale 3/5 pozycji wiecej nodes, Kiwipete inny bestmove (e2a6 -> d5e6), score 46->63, 30->29, 81->88, -166->-130, 74->81.
- A/B 50 gier paired movetime 80ms max-plies 160 book books/nimbus_book.txt, SPRT 0->5: A (nimbus-v4.2) 15W-7L-28D = 58.0%, B 42.0%, llr **+0.25** -> REJECT (prog llr <= -0.2 nie spelniony). Kod cofniety; champion pozostaje nimbus-v4.2.

## 2026-12-31 (tick, cloud team, cykl 11, mini)
- Narada 6 wypowiedzi, wybrany `king-attack-pawns` (King safety dolicza ataki wrogich pionow w strefe krola, waga 1; 1 linia w eval.cpp). Weryfikacja: startpos 10->10 cp, symetria 58/58, na 600 pozycjach ksiazki zmiana dotyka 0.3% pozycji (srednio -0.03 cp) — w otwarciu no-op.
- A/B 50 gier paired movetime 80ms max-plies 160 book books/nimbus_book.txt, SPRT 0->5: A (nimbus-v4.2) 7W-9L-34D = 48.0%, B 52.0%, llr **-0.11** -> REJECT (prog llr <= -0.2 nie spelniony). Kod cofniety; champion pozostaje nimbus-v4.2.

## 2026-12-31 (tick, cloud team, cykl 12, ostatni tick dnia)
- Narada 10 wypowiedzi, 3 kandydaci: K1 `hanging-pawns` (eval), K2 `qsearch-delta` (search, nps), K3 `tempo 10->16` (wycofany przez Ideatora po krytyce). Glosowanie: K1 5/5 (1 warunkowe - waga 16/12, llr <= -0.2), K2 0/5 (zapas), K3 0/5.
- Dane (Analyst): w `src/eval.cpp` blok Hanging liczy tylko N/B/R/Q - wolny pion nie jest liczony wcale. 400 pozycji ksiazki: wolny pion bity nasza figura 3.0%, luzne figury 1.0%. 221 pozycji poza ksiazka (self-play, ply>=16): wolny pion 14.5% vs luzne figury 4.5% (3.2x czesciej). Zmiana: `int np = popcount(pos.pieces(c, PAWN) & attackedByFoes & ~defended)` -> -np*16 mg / -12 eg (ataki N/B/R/Q, bez tensji pioniowej).
- Weryfikacja: build + smoke OK, startpos 10->10 cp, 1.e4 e5 2.Nf3 d5: THREATS 0 -> +16 (pion e5), symetria 60/60, 300 pozycji ksiazki: zmiana w 4.7% pozycji, srednio +0.75 cp.
- A/B 50 gier paired movetime 60ms max-plies 160 book books/nimbus_book.txt, SPRT 0->5: A (nimbus-v4.2) 9W-9L-32D = 50.0%, B 50.0%, llr **-0.01** -> REJECT (prog llr <= -0.2 nie spelniony). Kod cofniety; champion pozostaje nimbus-v4.2.

## 2026-12-31 (tick, cloud team, cykl 13, mini, ostatni)
- Narada 6 wypowiedzi, wybrany `qsearch-delta`: w `Search::quiesce` (bezszachowe bicia) delta pruning `stand + PieceValue[victim] + 200 <= alpha -> skip` przed SEE.
- Bench depth 12 (5 pozycji, OwnBook=false): nodes 728482 -> 644557 (-11.5%), czas 367 -> 317 ms (-14%), bestmove identyczne 5/5; Kiwipete score -163 -> -124 (przyciete beznadziejne bicia).
- A/B 50 gier paired movetime 60ms max-plies 160 book books/nimbus_book.txt, SPRT 0->5: A (nimbus-v4.2) 7W-9L-34D = 48.0%, B 52.0%, llr **-0.11** -> REJECT (prog llr <= -0.2 nie spelniony). Kod cofniety; champion pozostaje nimbus-v4.2.
- Podsumowanie ostatniego ticka dnia: 2 mini-cykle (hanging-pawns llr -0.01, qsearch-delta llr -0.11), oba REJECT; czas 50 gier movetime 60 ~ 4 min.
