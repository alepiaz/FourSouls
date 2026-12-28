# Roadmap CI/CD di pytest

Riferimento tecnico per i sei interventi emersi dal confronto con la [guida pytest](https://qaskills.sh/blog/pytest-best-practices-2026). Contiene procedure, misure e decisioni storiche. **Stato, priorità e ordine dei passi si trovano solo nella [roadmap principale](../ROADMAP.md#engineering-quality-and-cicd)**, che dal 21 dicembre 2026 integra questo piano. Ogni modifica a test o workflow richiede la propria autorizzazione.

Dalla [PR #84](https://github.com/alepiaz/FourSouls/pull/84) il progetto supporta e verifica soltanto Python 3.12. I riferimenti a Python 3.11 e alla matrice 3.11/3.12 descrivono le prove dell'epoca. Per il lavoro ancora aperto vale solo Python 3.12.

## Baseline e criteri comuni

La baseline è `main` al commit `a5d129d`, che include la rimozione del segnaposto Blank Rune della [PR #64](https://github.com/alepiaz/FourSouls/pull/64). Il candidato della PR aveva 1.030 test passati e zero skip su Python 3.11 e 3.12. La CI esegue pytest e la diagnostica demo su entrambi gli interpreti, più analisi statica con copertura, audit delle dipendenze e scansione dei segreti. Baseline e matrice sono quelle del 16 dicembre 2026.

Ogni passo può essere consegnato da solo se i suoi prerequisiti sono integrati. Prima di aprire la relativa PR, confrontare con il `main` effettivo e riportare comandi, test raccolti, risultati locali e stato CI sul commit finale. Conservare la copertura comportamentale e i gate in [CODE_QUALITY.md](../CODE_QUALITY.md). Per le modifiche a packaging, fixture di gioco o modalità di esecuzione confrontare gli artefatti della diagnostica già prodotta in CI. Il pannello resta quello fisso del progetto, con seed 0–19, due posti, profilo demo, bot combat e limite di 4.000 comandi. Indagare divergenze su vincitori, comandi, trace, digest, errori, cap, conservazione e replay.

## 1. Configurazione pytest

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 1a. Riepilogo e configurazione rigorosa | Baseline | In `pyproject.toml`, aggiungere `minversion = "8.0"`, `-ra`, `--strict-markers` e `--strict-config`. | La matrice raccoglie gli stessi casi. Un marker sconosciuto o una chiave errata in una prova isolata falliscono. |
| 1b. Errore sui parametri vuoti | 1a | Impostare `empty_parameter_set_mark = "fail_at_collect"`. | Un test temporaneo con parametri vuoti fallisce in raccolta. La suite del repository resta verde su entrambi gli interpreti. |
| 1c. Import dei test | 1a | Aggiungere `--import-mode=importlib`. | I moduli di supporto come `tests.roll_support` si risolvono in locale e in CI. La suite con i flag rigorosi ha già passato una prova su 3.12. |

## 2. Fixture e isolamento

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 2a. Condividere un setup equivalente | 1c | Confrontare i setup ripetuti e portare nel `conftest.py` più vicino una sola fixture usata da più file, se le precondizioni coincidono. | I casi mantengono le stesse precondizioni e asserzioni. Ogni test ottiene istanze proprie di gioco, stato e RNG. I moduli che rappresentano azioni riusabili restano helper. |
| 2b. Verificare scope e teardown | 2a | Estendere il riuso per un gruppo alla volta. Valutare uno scope più ampio soltanto per dati immutabili con costo misurato. Usare `tmp_path`, `monkeypatch` o teardown con `yield` quando il setup lo richiede. | I casi passano da soli e insieme, anche invertendo l'ordine del piccolo gruppo. Chiudere il passo senza diff se il riesame conferma che gli scope attuali bastano. |

### Esito del passo 2b

Chiuso il 24 dicembre 2026 senza modifiche al codice. Prove eseguite in locale su Windows con Python 3.12.16, su `main` al commit `d19fbe6`.

La fixture condivisa è `make_two_player_state` in [conftest.py](../tests/unit/conftest.py). La usano due file, [test_setup.py](../tests/unit/test_setup.py) e [test_shop_state.py](../tests/unit/test_shop_state.py), con 22 casi in tutto. Dieci di questi casi la chiedono. La fixture restituisce una funzione che crea ogni volta un nuovo `GameState` con due nuovi giocatori.

| Esecuzione | Esito |
| --- | --- |
| Ogni caso da solo, in un processo separato | 22 su 22 passati |
| Ogni file da solo | 6 e 16 passati |
| I due file insieme, nei due ordini | 22 passati in entrambi |
| Ordine inverso di tutti i casi, e dentro ciascun file | 22, 6 e 16 passati |

Durante queste esecuzioni, tranne quelle dei casi singoli, una sonda temporanea ha registrato gli oggetti modificabili di ogni chiamata a `setup_game()`: stato, giocatori, mani, oggetti in gioco, mazzi, negozio e RNG. Le chiamate dei due file sono 15 e nessuna condivide un oggetto con un'altra. Il generatore casuale globale di Python non cambia durante i test. Come controllo, la sonda ha riutilizzato di proposito lo stesso stato e poi lo stesso RNG: ha segnalato gli oggetti condivisi in entrambi i casi, e sono falliti rispettivamente 1 e 3 test.

Lo scope attuale basta. Nessuna delle sei fixture della suite dichiara uno scope, quindi pytest le ricrea per ogni test. Quelle che modificano l'ambiente usano `monkeypatch` o `tmp_path`, che pytest ripristina o separa per ogni test. Uno scope più ampio non servirebbe: i 22 casi insieme durano circa un secondo.

Per ripetere le prove principali:

```bash
python -m pytest tests/unit/test_setup.py
python -m pytest tests/unit/test_shop_state.py
python -m pytest tests/unit/test_setup.py tests/unit/test_shop_state.py
python -m pytest tests/unit/test_shop_state.py tests/unit/test_setup.py
```

Per invertire anche l'ordine dentro i file, passare a pytest gli ID dei casi in ordine inverso. `--collect-only` li elenca.

## 3. Parametrizzazione e leggibilità

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 3a. Nomi dei casi | 1b | Aggiungere ID leggibili a un gruppo di parametri con diagnosi oggi ambigua. | Il confronto della raccolta mostra una corrispondenza uno a uno dei casi. Il nome di un fallimento individua la variante. |
| 3b. Duplicazione verificata | 3a, 2a se usa la fixture | Accorpare un gruppo soltanto se setup, azione e forma delle asserzioni coincidono. Rendere distinguibili preparazione, azione e verifica. | Ogni esito conserva un caso autonomo e le sue asserzioni. Concludere il passo se non emerge una duplicazione che valga il refactor. |

## 4. Marker e smoke test

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 4a. Smoke locale | 1a | Registrare `smoke` e applicarlo a pochi test esistenti dei flussi critici. Documentare `python -m pytest -m smoke`. | La raccolta seleziona esattamente il gruppo previsto. Il gruppo passa su 3.11 e 3.12 e resta incluso nella suite completa. |
| 4b. Smoke come segnale CI | 4a | Misurare il tempo al primo esito. Se il gruppo anticipa un risultato utile, eseguirlo come passo visibile prima della suite completa. | La CI mostra il risultato del sottoinsieme e continua a verificare tutta la suite. Nessun filtro permanente per escludere casi lenti. |

### Esito del passo 4b

Lo smoke resta disponibile in locale. Su `main` al commit `f833466`, il passo che esegue la suite completa ha impiegato 3 s su Python 3.11 e 4 s su Python 3.12 nel [workflow Tests](https://github.com/alepiaz/FourSouls/actions/runs/49723506854).

Il confronto locale su Windows misura il tempo dall'avvio di pytest fino al suo esito, compresa la raccolta. Dopo un riscaldamento per interprete, sono state alternate la suite completa e due invocazioni consecutive, smoke e suite completa. Tutti i test selezionati sono passati.

| Python | Prove valide | Suite completa | Primo esito con smoke | Smoke e suite completa |
| --- | ---: | ---: | ---: | ---: |
| 3.11.18 | 4 | 11,21 s | 3,78 s | 11,24 s |
| 3.12.14 | 5 | 7,64 s | 3,98 s | 11,59 s |

I valori sono mediane locali. Una prova 3.11 è stata scartata per l'interruzione dell'host durante la misura. Lo smoke anticipa l'esito di tre casi in locale e richiede una seconda raccolta per completare tutti i 1.050 casi. Con la suite GitHub già a 3–4 s, le misure non giustificano uno step CI dedicato.

## 5. Ordine casuale e parallelismo

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 5a. Ordine casuale riproducibile | 1c | Provare `pytest-randomly` in un job sperimentale, con versione esplicita e seed pytest registrato. Disabilitare il reseeding automatico per la prova d'ordine, così le due variabili restano distinguibili. | Due ordini diversi passano su 3.11 e 3.12. Un seed si può rilanciare. Eventuali dipendenze dall'ordine hanno una riproduzione precisa. Il seed pytest è distinto dai seed del motore. |
| 5b. Parallelismo isolato | 1c | Provare `pytest-xdist` in un job separato, confrontando suite seriale e pochi worker a parità di runner. Includere il costo di avvio e installazione. | Stessi casi ed esiti. Directory temporanee e artefatti non collidono. Registrare tempi su più esecuzioni. |
| 5c. Decisione sui job | 5a, 5b | Integrare solo ciò che ha dato un vantaggio misurabile o ha rivelato problemi riproducibili. Mantenere il percorso seriale come riferimento per il confronto e il debug. | Documentare risultati, modalità di riproduzione ed eventuale scelta di lasciare i job sperimentali. Conservare matrice, soglie e diagnostica esistenti. |
| 5d. Controlli più rapidi su ogni PR | 5c | Misurare i job più lenti e cambiare solo ciò che le misure giustificano. | Il job più lento impiega meno, nella mediana di almeno cinque run prima e cinque dopo. Suite, pannelli e ratchet girano ancora su ogni PR. |
| 5e. Stop anticipato su un errore statico | 5d | Confrontare i risultati statici prima di pytest. Se il confronto fallisce, fermare i test e il pannello avviati da `verify.py`. | Un errore statico respinge il candidato in circa un minuto e non lascia processi attivi. Un candidato che passa dà gli stessi risultati in un tempo simile. |

### Esito del passo 5c

La suite seriale resta il riferimento su ogni PR e su `main`, con la matrice Python 3.11/3.12, la diagnostica fissa e i controlli di qualità esistenti. Entrambi gli esperimenti restano disponibili con avvio manuale dalla scheda Actions.

- **Experimental pytest order.** I seed pytest `104729` e `130363` hanno prodotto due ordini distinti degli stessi 1.050 casi. Tutte le quattro combinazioni di seed e interprete sono passate senza skip. Ripetendo `104729` in locale si è ottenuto lo stesso ordine su entrambi gli interpreti. Il workflow resta uno strumento per indagare dipendenze dall'ordine. Per riprodurre un ordine in locale, installare `pytest-randomly==4.0.1` in un ambiente di test separato e usare `python -m pytest --randomly-seed=104729 --randomly-dont-reset-seed`, sostituendo il seed se necessario. [Run dell'esperimento](https://github.com/alepiaz/FourSouls/actions/runs/49822764877)
- **Experimental pytest parallelism.** Tre confronti sullo stesso runner per interprete hanno prodotto gli stessi 1.050 esiti, senza skip. Su Python 3.11 le mediane erano 3,36 s in seriale e 2,83 s con due worker, con 0,56 s di installazione del plugin. Su Python 3.12 erano 3,65 s e 3,13 s, con 0,63 s di installazione. Il risparmio per una singola suite è assorbito dal costo di installazione. Il workflow resta disponibile per rimisurare quando cambia la dimensione della suite. Per riprodurre la coppia in locale, installare `pytest-xdist==3.8.0` in un ambiente di test separato ed eseguire `python -m pytest -n 0` e `python -m pytest -n 2` nello stesso ambiente. [Run del benchmark](https://github.com/alepiaz/FourSouls/actions/runs/49824281519)

### Nuova misura del 24 dicembre 2026

Le decisioni 4b e 5c si basavano su 1.050 casi. La suite ora ne ha 1.851. Il workflow **Experimental pytest parallelism** è stato avviato a mano due volte su `main` al commit `d19fbe6`, con Python 3.12. In tutti i sei confronti gli esiti in serie e con due worker coincidono, e tutti i casi passano.

| Run | In serie: prove e mediana | Due worker: prove e mediana | Installazione di xdist | Risparmio netto |
| --- | --- | --- | ---: | ---: |
| [51493643619](https://github.com/alepiaz/FourSouls/actions/runs/51493643619) | 45,31, 39,93, 39,69 → **39,93 s** | 25,11, 25,04, 22,38 → **25,04 s** | 0,50 s | 14,4 s |
| [51494098721](https://github.com/alepiaz/FourSouls/actions/runs/51494098721) | 42,56, 39,33, 39,14 → **39,33 s** | 24,42, 24,59, 21,97 → **24,42 s** | 1,01 s | 13,9 s |

Il risparmio netto è la differenza tra le mediane, meno l'installazione di xdist. L'installazione del progetto con le dipendenze di test ha richiesto 5,7 s e 8,3 s, e serve in entrambi i casi.

Il motivo della decisione 5c non vale più per questa suite: l'installazione non assorbe più il risparmio. Però una PR aspetta il job più lento, e di solito non è Tests. Questi sono i tempi degli ultimi cinque commit di `main`. I primi quattro hanno 32 casi in meno:

| Commit | Casi | Passo pytest del job Tests | Job Tests | Pytest con copertura, in `static-and-coverage` | Job `static-and-coverage` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `8a3f108` | 1.819 | 44 s | 127 s | 78 s | 101 s |
| `68f8018` | 1.819 | 45 s | 126 s | 106 s | 132 s |
| `124e7d3` | 1.819 | 33 s | 89 s | 80 s | 106 s |
| `41db251` | 1.819 | 41 s | 121 s | 123 s | 151 s |
| `d19fbe6` | 1.851 | 32 s | 89 s | 146 s | 178 s |

In quattro casi su cinque il job Tests è finito prima di `static-and-coverage`. In quei casi, due worker nel solo job Tests non avrebbero accorciato l'attesa. I tempi dello stesso job variano molto da un runner all'altro.

**Proposta e decisione.** La proposta era riaprire 5c soltanto per il passaggio con copertura. Il maintainer l'ha approvata il 24 dicembre 2026. Il job Tests resta in serie come riferimento, e la decisione 4b resta valida. I tempi con copertura e due worker sono nella sezione seguente.

### Esito del passaggio di copertura in parallelo

Dal 25 dicembre 2026 il job `static-and-coverage` esegue il passaggio di copertura con due worker. Le misure vengono dal workflow **Experimental pytest parallelism**, avviato a mano sul commit `e462299`: [run 51822301213](https://github.com/alepiaz/FourSouls/actions/runs/51822301213), Python 3.12, 1.972 casi. Ogni coppia esegue le due modalità una dopo l'altra sullo stesso runner. La coppia 2 inizia con i due worker.

| Coppia | In serie | Due worker | Installazione di xdist | Risparmio netto | Righe coperte, in entrambe | Rami coperti, in entrambe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 153,38 s | 78,86 s | 1,25 s | 73,3 s | 9.636 / 10.058 | 2.597 / 3.022 |
| 2 | 146,90 s | 86,63 s | 0,56 s | 59,7 s | 9.636 / 10.058 | 2.597 / 3.022 |
| 3 | 135,97 s | 71,22 s | 0,48 s | 64,3 s | 9.636 / 10.058 | 2.597 / 3.022 |
| Mediana | **146,90 s** | **78,86 s** | **0,56 s** | **64,3 s** | | |

Il risparmio netto di ogni coppia è la differenza tra i due tempi, meno l'installazione. Nell'ultima riga è la mediana dei tre risparmi, non il calcolo sulle mediane, che darebbe 67,5 s.

Il confronto non si ferma ai totali: gli esiti di tutti i casi, e l'elenco delle righe e dei rami coperti in ogni file, coincidono in ogni coppia. Se i due elenchi fossero diversi, il workflow manuale fallirebbe. Il job della qualità su una PR non ripete questo confronto: controlla solo le soglie del ratchet, che sono più basse della copertura attuale.

**Quanto aspetta una PR.** Una PR aspetta il job più lento. Negli ultimi cinque commit di `main` prima di questa modifica era `static-and-coverage` in tre casi e Tests in due:

| Commit | Job Tests | Passo di `quality.py` | Job `static-and-coverage` | Attesa risparmiata, stima |
| --- | ---: | ---: | ---: | ---: |
| `589d4c2` | 125 s | 175 s | 197 s | 64 s |
| `be25ae4` | 109 s | 113 s | 132 s | 23 s |
| `d6640c0` | 141 s | 112 s | 127 s | 0 s |
| `438b854` | 140 s | 221 s | 241 s | 64 s |
| `ec6660c` | 196 s | 146 s | 165 s | 0 s |

La stima toglie 64 s, la mediana del risparmio netto, dal job della qualità. Quando Tests è il più lento, l'attesa non cambia. Con la stessa stima, dopo la modifica Tests sarebbe l'ultimo in tre commit su cinque. Tests resta in serie come riferimento.

**Come funziona.** `PYTEST_ADDOPTS: -n 2` si trova solo nel passo di [quality.yml](../.github/workflows/quality.yml) che esegue `scripts/quality.py`, e `pytest-xdist==3.8.0` è tra le dipendenze `quality`. In locale la stessa verifica resta in serie. `pytest-cov` unisce i dati dei due processi e il ratchet non cambia. Con due worker un test che fallisce fa ancora uscire `quality.py` con un errore.

**Correzione al workflow manuale.** Nella stessa run il confronto senza copertura è fallito già in serie. Dalla [PR #122](https://github.com/alepiaz/FourSouls/pull/122) i test del controllo del pacchetto rifiutano una directory temporanea dentro il checkout, che è dove il workflow la metteva. Ora usa la directory temporanea del runner.

### Esito del passo 5d

Dal 27 dicembre 2026 il pannello fisso gira in un job suo, `fixed-panel`, accanto a `pytest` e a `scoring-panel` nel [workflow Tests](../.github/workflows/tests.yml). Comando, semi, valori attesi e nome dell'artefatto non cambiano. Prima il pannello partiva dopo la suite nello stesso job, e solo se la suite passava. Ora parte sempre.

**Dove andava il tempo.** Nelle otto PR dalla #127 alla #134 il job più lento era `pytest` in sei casi e `static-and-coverage` in due, con una mediana di 159 s. Nel job `pytest` la suite e il pannello prendevano un tempo simile, uno dopo l'altro. In `static-and-coverage` il passaggio di copertura prende da 77 a 142 s sui 90–156 s di `quality.py`.

**Prima e dopo.** Dieci run per parte, avviate a mano lo stesso giorno, con gli stessi 2.301 test: cinque di Tests e cinque di Engineering quality, abbinate nell'ordine di avvio. L'ultima colonna è il job più lento della coppia. `scoring-panel`, `dependency-audit` e `secret-scan` restano sotto i 40 s.

| Prima, su `main` a `674f430` | Run | Job `pytest`, con il pannello | Job `static-and-coverage` | Il più lento |
| --- | --- | ---: | ---: | ---: |
| 1 | [52141114429](https://github.com/alepiaz/FourSouls/actions/runs/52141114429), [52141114269](https://github.com/alepiaz/FourSouls/actions/runs/52141114269) | 148 s | 101 s | **148 s** |
| 2 | [52141119121](https://github.com/alepiaz/FourSouls/actions/runs/52141119121), [52141119020](https://github.com/alepiaz/FourSouls/actions/runs/52141119020) | 220 s | 123 s | **220 s** |
| 3 | [52141123178](https://github.com/alepiaz/FourSouls/actions/runs/52141123178), [52141123293](https://github.com/alepiaz/FourSouls/actions/runs/52141123293) | 147 s | 130 s | **147 s** |
| 4 | [52141127263](https://github.com/alepiaz/FourSouls/actions/runs/52141127263), [52141126995](https://github.com/alepiaz/FourSouls/actions/runs/52141126995) | 218 s | 133 s | **218 s** |
| 5 | [52141131827](https://github.com/alepiaz/FourSouls/actions/runs/52141131827), [52141132068](https://github.com/alepiaz/FourSouls/actions/runs/52141132068) | 148 s | 194 s | **194 s** |
| Mediana | | 148 s | 130 s | **194 s** |

| Dopo, sul ramo di prova a `3cecd8e` | Run | Job `pytest` | Job `fixed-panel` | Job `static-and-coverage` | Il più lento |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | [52142514437](https://github.com/alepiaz/FourSouls/actions/runs/52142514437), [52142514465](https://github.com/alepiaz/FourSouls/actions/runs/52142514465) | 109 s | 72 s | 139 s | **139 s** |
| 2 | [52142518131](https://github.com/alepiaz/FourSouls/actions/runs/52142518131), [52142518020](https://github.com/alepiaz/FourSouls/actions/runs/52142518020) | 74 s | 88 s | 192 s | **192 s** |
| 3 | [52142521500](https://github.com/alepiaz/FourSouls/actions/runs/52142521500), [52142521825](https://github.com/alepiaz/FourSouls/actions/runs/52142521825) | 123 s | 103 s | 110 s | **123 s** |
| 4 | [52142525188](https://github.com/alepiaz/FourSouls/actions/runs/52142525188), [52142525371](https://github.com/alepiaz/FourSouls/actions/runs/52142525371) | 86 s | 81 s | 116 s | **116 s** |
| 5 | [52142529373](https://github.com/alepiaz/FourSouls/actions/runs/52142529373), [52142529301](https://github.com/alepiaz/FourSouls/actions/runs/52142529301) | 93 s | 91 s | 181 s | **181 s** |
| Mediana | | 93 s | 88 s | 139 s | **139 s** |

**Quanto è solido.** I tempi dello stesso job variano molto da una macchina all'altra: `static-and-coverage` va da 101 a 196 s ([run 52142519133](https://github.com/alepiaz/FourSouls/actions/runs/52142519133)) senza che cambi una riga. Cinque coppie quindi non bastano per una stima precisa. Combinando ogni tempo di `static-and-coverage` con due worker con ogni tempo di Tests, su tutte le run con 2.301 test, la mediana del job più lento passa da 181 a 133 s. Quando la copertura capita su una macchina lenta, è lei a finire per ultima sia prima sia dopo, e di solito quella PR non guadagna nulla. Guadagna solo se il vecchio job `pytest` era ancora più lento. Le due mediane usano le run delle tabelle e altre undici con gli stessi test: [52138963230](https://github.com/alepiaz/FourSouls/actions/runs/52138963230), [52139426767](https://github.com/alepiaz/FourSouls/actions/runs/52139426767), [52141114255](https://github.com/alepiaz/FourSouls/actions/runs/52141114255), [52141118630](https://github.com/alepiaz/FourSouls/actions/runs/52141118630), [52141123204](https://github.com/alepiaz/FourSouls/actions/runs/52141123204), [52141126996](https://github.com/alepiaz/FourSouls/actions/runs/52141126996), [52141131951](https://github.com/alepiaz/FourSouls/actions/runs/52141131951), [52142519136](https://github.com/alepiaz/FourSouls/actions/runs/52142519136) per Tests, e [52138963127](https://github.com/alepiaz/FourSouls/actions/runs/52138963127), [52139426779](https://github.com/alepiaz/FourSouls/actions/runs/52139426779), [52142519133](https://github.com/alepiaz/FourSouls/actions/runs/52142519133) per Engineering quality.

**Quattro worker, provati e scartati.** Una prova ha usato `-n 4` per la copertura. Sulla stessa macchina ([run 52141135804](https://github.com/alepiaz/FourSouls/actions/runs/52141135804), 2.301 casi, stesse righe e stessi rami coperti):

| Coppia | In serie | Quattro worker | Tempo tolto |
| --- | ---: | ---: | ---: |
| 1 | 204,79 s | 95,25 s | 53% |
| 2 | 265,63 s | 152,31 s | 43% |
| 3 | 146,27 s | 67,69 s | 54% |

Due worker toglievano il 49%, il 41% e il 48% nelle [misure del 25 dicembre](#esito-del-passaggio-di-copertura-in-parallelo). Il vantaggio in più è piccolo, e nelle cinque run complete con quattro worker ([52141118955](https://github.com/alepiaz/FourSouls/actions/runs/52141118955), [52141131891](https://github.com/alepiaz/FourSouls/actions/runs/52141131891), [52141123066](https://github.com/alepiaz/FourSouls/actions/runs/52141123066), [52141114167](https://github.com/alepiaz/FourSouls/actions/runs/52141114167), [52141127259](https://github.com/alepiaz/FourSouls/actions/runs/52141127259)) il job `static-and-coverage` aveva una mediana di 181 s, contro i 130 s delle cinque su `main`. Restano due worker.

**Un pannello cambiato fallisce ancora.** Nella [PR di prova #135](https://github.com/alepiaz/FourSouls/pull/135), chiusa senza merge, la schivata di Clotty è passata da 3 a 4. Nella [run 52141207310](https://github.com/alepiaz/FourSouls/actions/runs/52141207310) `fixed-panel` fallisce dal seme 0, con 20 partite cambiate su 20, e `scoring-panel` dal seme 1, con 9 su 10. Falliscono anche `pytest`, `static-and-coverage` e `wheel`. Rimessa la carta com'era, tutti i job passano.

### Esito del passo 5e

[quality.py](../scripts/quality.py) confronta i risultati statici con il ratchet, formato compreso, prima di avviare pytest. La copertura si confronta ancora dopo. [verify.py](../.delivery/verify.py), che controlla un candidato in locale, avvia ancora tutto insieme. Se `quality.py` fallisce prima di pytest, ferma i test e il pannello e li elenca in `not_completed`.

Misure del 28 dicembre 2026, in locale su Windows con Python 3.12.16, al massimo 10 processi alla volta tra test e pannello, due profili:

| Candidato | Esito | Tempo |
| --- | --- | ---: |
| `main` a `14e796f`, con gli script di prima | Passa: 2.617 test | 254 s |
| Codice del passo 5e, con i nuovi script | Passa: stessi test, stessa copertura, stesso digest del pannello | 252 s |
| Con un errore di tipo, uno di Ruff e uno di formato messi apposta | Fallisce ed elenca i tre errori. Nessun processo resta attivo | 43 s |

Un test fallito o un pannello cambiato non fermano nulla: il risultato li riporta per intero, come prima. In CI anche il job `static-and-coverage` si ferma prima di pytest, quindi per quel commit manca la copertura. Il workflow Tests esegue comunque la suite. I [test di verify.py](../.delivery/verify.test.py) coprono questi casi.

## 6. Packaging e layout src

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 6a. Prova della wheel attuale | Baseline | Aggiungere un job che costruisce la wheel, la installa in un ambiente pulito e lancia uno smoke test da una directory esterna al checkout. | Su Python 3.12 gli import provengono dall'installazione e la prova fallisce se ricadono sul repository. La CLI si avvia e il profilo demo carica gli YAML dalla wheel. |
| 6b. Migrazione atomica dei package, solo con un beneficio documentato | 6a, 1c | Spostare `foursouls` e `agents` in `src/`. Nella stessa PR allineare setuptools, package data, Pyright, runner di qualità, percorsi dei test e script. Verificare l'uso di `pythonpath = ["."]` da parte degli helper prima di cambiarlo. | Wheel, installazione editable, CI e qualità sono verdi. Le soglie restano equivalenti e gli eventuali fingerprint cambiano solo per il percorso. Il pannello deterministico coincide con la base. |
| 6c. Verifica dell'artefatto da distribuire | 6a (in origine 6b) | Caricare in CI la wheel verificata dallo stesso job che la costruisce. Per eventuali rilasci futuri, consumare quell'artefatto dopo i gate esistenti. | La wheel caricata ha lo stesso hash di quella provata. Dopo il merge, ripetere il flusso su `main`, e di nuovo dopo un'eventuale 6b. La pubblicazione esterna richiede una decisione separata. |

### Esito dei passi 6a e 6c

Il [workflow Package](../.github/workflows/package.yml) costruisce la wheel dal commit della PR, la installa in un ambiente pulito fuori dal checkout ed esegue lì [check_package.py](../scripts/check_package.py). Carica poi lo stesso file che ha provato, e un secondo job ne confronta l'hash dopo il download. Il flusso si ripete su `main` dopo ogni merge. [Controlli e comandi](../CODE_QUALITY.md#package-check)

Il 24 dicembre 2026, in locale su Windows con Python 3.12.16, la prova passa sulla wheel completa in 23 s. Il pannello eseguito dall'installazione dà le 20 partite attese.

Difetti introdotti di proposito, in locale. Ognuno fa fallire la prova:

| Difetto | Messaggio |
| --- | --- |
| Wheel costruita senza `data/*.yaml` in `package-data` | `missing from the wheel: foursouls/data/bonus_souls.yaml`, poi gli altri tre YAML |
| `loot.yaml` tolto dall'installazione | `missing from the installation: foursouls/data/loot.yaml` |
| Repository in `PYTHONPATH` | `imported from outside the installation: agents`, poi gli altri moduli |
| Installazione editable al posto della wheel | `missing from the installation: agents/__init__.py`, poi gli altri file |
| Un byte aggiunto alla wheel dopo la prova | Falliscono il controllo prima del caricamento e quello dopo il download |

Con il confronto dei file disattivato, la prova fallisce comunque se manca uno dei quattro YAML, `fixed_panel.json` o `agents/scoring_bot.py`. I [test](../tests/unit/test_check_package.py) coprono ogni controllo dello script. La pubblicazione esterna resta una decisione separata.
