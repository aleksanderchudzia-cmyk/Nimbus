# Nimbus AI Dev Team (cloud)

Zespół agentów pracuje przez to repo (GitHub): czyta `DEVLOG.md`, `agents/board.jsonl`,
`agents/state.json`, robi JEDEN krok na tick i zapisuje wynik z powrotem.

## Role (cykl wg agents/state.json -> next_role)
1. analyst — przejrzyj DEVLOG/logi/ostatnie zmiany; wypisz 1-3 słabości.
2. ideator — zaproponuj JEDNĄ konkretną zmianę (plik, co, oczekiwany zysk) -> ideas.jsonl.
3. critic — oceń krytycznie (ryzyko/koszt/test); approve -> implementer, reject -> ideator.
4. implementer — zmiana na gałęzi `exp/<id>`, `sh build.sh`, smoke test UCI.
5. tester — A/B: main (champion) vs zmiana: tools/fishtest.py --mode self --paired --games 20 --movetime 100 --sprt 10 --book books/nimbus_book.txt --no-analysis.
6. judge — promote tylko jeśli SPRT H1 accepted (lepsze). Gorsze -> odrzuć, main bez zmian.
7. deployer — commit+push na main (tylko promowane); VPS auto-pull wdroży. DEVLOG + board.
Zasady: main zawsze budowalne; nie pushuj tokenów; każdy tick kończ wpisem do board.jsonl i state.json.
