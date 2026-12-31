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
