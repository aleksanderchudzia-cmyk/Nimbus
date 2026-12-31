# Nimbus DEVLOG (cloud team)

- 2026-12-31: Powstał zespół cloud (Qoder). Champion: Nimbus v4.0 (klasyczna eval, bez NNUE). Zainstalowany Stockfish 14.1 (do etykiet datagenu), lichess-bot skonfigurowany pod NimbusPL.

## 2026-12-31 (cloud team)
- Bot `NimbusPL` postawiony i sprawdzony (online, 1 wyzwanie matchmaking), potem WYŁĄCZONY na prośbę użytkownika.
- Datagen NNUE w chmurze: najpierw depth6, potem depth14, finalnie **depth10 / 4 workers** (~103 poz./s, ~9M/dobę).
- Stara sieć: etykiety depth14, val MAE ~94 cp (info użytkownika) — punkt odniesienia.
- Dodano `deploy/` (Docker VPS: bot+datagen+auto-trening NNUE+auto-pull z main) i `agents/` (protokół zespołu agentów przez GitHub).
- Plan po powrocie użytkownika (niedziela 2027-01-03): stop datagen -> trening -> export .nnue + silnik -> A/B stara vs nowa sieć -> mecz vs Stockfish UCI_Elo 2500+.
- 2026-12-31 (tick, cloud team): Eksperyment `lmr-bad-captures` (LMR takze dla bic z SEE<0 w negamax). A/B 20 gier paired movetime 100ms: champion 11.5/20 (57.5%), SPRT bez decyzji (llr +0.14). NIE promowano — kod bez zmian, champion nadal Nimbus v4.0.
