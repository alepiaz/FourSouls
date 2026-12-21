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

### Esito del passo 5c

La suite seriale resta il riferimento su ogni PR e su `main`, con la matrice Python 3.11/3.12, la diagnostica fissa e i controlli di qualità esistenti. Entrambi gli esperimenti restano disponibili con avvio manuale dalla scheda Actions.

- **Experimental pytest order.** I seed pytest `104729` e `130363` hanno prodotto due ordini distinti degli stessi 1.050 casi. Tutte le quattro combinazioni di seed e interprete sono passate senza skip. Ripetendo `104729` in locale si è ottenuto lo stesso ordine su entrambi gli interpreti. Il workflow resta uno strumento per indagare dipendenze dall'ordine. Per riprodurre un ordine in locale, installare `pytest-randomly==4.0.1` in un ambiente di test separato e usare `python -m pytest --randomly-seed=104729 --randomly-dont-reset-seed`, sostituendo il seed se necessario. [Run dell'esperimento](https://github.com/alepiaz/FourSouls/actions/runs/49822764877)
- **Experimental pytest parallelism.** Tre confronti sullo stesso runner per interprete hanno prodotto gli stessi 1.050 esiti, senza skip. Su Python 3.11 le mediane erano 3,36 s in seriale e 2,83 s con due worker, con 0,56 s di installazione del plugin. Su Python 3.12 erano 3,65 s e 3,13 s, con 0,63 s di installazione. Il risparmio per una singola suite è assorbito dal costo di installazione. Il workflow resta disponibile per rimisurare quando cambia la dimensione della suite. Per riprodurre la coppia in locale, installare `pytest-xdist==3.8.0` in un ambiente di test separato ed eseguire `python -m pytest -n 0` e `python -m pytest -n 2` nello stesso ambiente. [Run del benchmark](https://github.com/alepiaz/FourSouls/actions/runs/49824281519)

## 6. Packaging e layout src

| Passo | Dipende da | Modifica minima | Criterio di uscita |
| --- | --- | --- | --- |
| 6a. Prova della wheel attuale | Baseline | Aggiungere un job che costruisce la wheel, la installa in un ambiente pulito e lancia uno smoke test da una directory esterna al checkout. | Su Python 3.12 gli import provengono dall'installazione e la prova fallisce se ricadono sul repository. La CLI si avvia e il profilo demo carica gli YAML dalla wheel. |
| 6b. Migrazione atomica dei package, solo con un beneficio documentato | 6a, 1c | Spostare `foursouls` e `agents` in `src/`. Nella stessa PR allineare setuptools, package data, Pyright, runner di qualità, percorsi dei test e script. Verificare l'uso di `pythonpath = ["."]` da parte degli helper prima di cambiarlo. | Wheel, installazione editable, CI e qualità sono verdi. Le soglie restano equivalenti e gli eventuali fingerprint cambiano solo per il percorso. Il pannello deterministico coincide con la base. |
| 6c. Verifica dell'artefatto da distribuire | 6a (in origine 6b) | Caricare in CI la wheel verificata dallo stesso job che la costruisce. Per eventuali rilasci futuri, consumare quell'artefatto dopo i gate esistenti. | La wheel caricata ha lo stesso hash di quella provata. Dopo il merge, ripetere il flusso su `main`, e di nuovo dopo un'eventuale 6b. La pubblicazione esterna richiede una decisione separata. |
