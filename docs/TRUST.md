# PhotoShield Trust Kit — "provare il vero" invece di "impedire il falso"

## Perché
Nessuno strumento può impedire a un modello di generare o modificare un'immagine di te: la protezione pixel
(PhotoGuard e simili) è sperimentale, aggira-bile e valida solo su alcuni modelli. Anche i "rilevatori di
deepfake" sbagliano spesso. Quello che funziona di più è l'opposto: rendere **facile dimostrare cosa è vero**
e **avere un piano pronto** quando compare un falso.

## Come funziona (3 passi, gratis)
1. **Firmi** le tue foto/dichiarazioni con una chiave tua (Ed25519). La chiave privata resta solo con te.
2. **Pubblichi il fingerprint** della tua chiave sui tuoi canali ufficiali (sito, bio, profilo verificato).
3. **Chiunque verifica**: dato un manifest firmato e un'immagine, il Trust Kit dice se l'immagine corrisponde a
   un originale firmato dalla tua chiave. Se la chiave non coincide con il fingerprint ufficiale, avvisa.
   Si può fare **dal browser, senza installare nulla e senza caricare niente**: pagina `docs/index.html`
   (GitHub Pages: `https://giuricx.github.io/PhotoShield/`).

```powershell
python -m photoshield.trust keygen --out keys                      # una sola volta
# proteggi la foto con l'app: scarica il PNG e il manifest .json
python -m photoshield.trust sign foto_photoshield.json --handle IlTuoNome
python -m photoshield.trust verify sospetta.jpg foto_photoshield_signed.json --fingerprint "ec3c 2a3d ..."
python -m photoshield.trust evidence sospetta.jpg foto_photoshield_signed.json --out pacchetto_prove.zip
python -m photoshield.trust publish --handle IlTuoNome --out sito  # index.html + fingerprint.json
python -m photoshield.trust stamp foto_photoshield_signed.json     # data certa, se `ots` è installato
```
Le stesse operazioni di firma e creazione del registro sono nella scheda **Firma** dell'app Streamlit:
la chiave privata resta in memoria, non viene mai inviata da nessuna parte.
Per una **data certa** aggiungi un timestamp esterno gratuito al manifest firmato (OpenTimestamps:
`pip install opentimestamps-client`, poi `ots stamp` — il comando `trust stamp` lo esegue se lo trova).

## Pagina pubblica (registro)
`publish` scrive due file da caricare sul tuo sito (o GitHub Pages, o qualunque spazio statico):
`fingerprint.json` (leggibile da programma) e `index.html` (leggibile da una persona).
Metti il link in bio/profilo: è questo che lega la chiave alla persona vera, perché chi verifica
confronta il fingerprint del file firmato con quello pubblicato da te, non con quello che arriva
insieme all'immagine. Non serve alcun server: sono file statici.

## Cosa prova e cosa NO
- Prova: "questo file corrisponde a un originale firmato da questa chiave, in questa data".
- NON prova che un file senza firma sia falso. NON impedisce a nessuno di creare falsi.
- Attacco da conoscere: chiunque può firmare **la foto di un altro** con la propria chiave. Per questo contano
  due cose: il fingerprint pubblicato sui canali ufficiali (lega la chiave alla persona) e la data certa
  (chi ha firmato per primo).
- L'impronta percettiva è indicativa: foto molto modificate possono non corrispondere.
- Più persone lo usano, più "un contenuto ufficiale senza firma" diventa sospetto: serve adozione.
- La chiave privata cifrata va tenuta al sicuro e **non va mai caricata su GitHub** (`*.pem` e `keys/` sono ignorati).

## Se compare un falso: piano d'azione
1. Non interagire con chi lo ha pubblicato e non condividere il falso.
2. Screenshot con URL, data e ora; salva i link.
3. Genera il pacchetto prove (`evidence`): contiene hash ed esito del controllo, **non** l'immagine sospetta.
4. Segnala alla piattaforma ("impersonificazione" / "contenuto manipolato").
5. Immagini intime diffuse senza consenso: **StopNCII.org** (gratuito, l'hash si calcola sul tuo dispositivo e
   l'immagine non viene caricata); se eri minorenne: **takeitdown.ncmec.org**.
6. In Italia: Polizia Postale (commissariatodips.it); per immagini intime anche il Garante privacy. Per gli aspetti
   legali parla con un avvocato: questo progetto non dà pareri legali.
7. Avvisa chi ti conosce dai tuoi canali ufficiali.

## Contro truffe con voce o video clonati (la protezione più efficace)
- Concorda con famiglia/colleghi una **parola d'ordine** che non è mai stata scritta online.
- Se arriva una richiesta urgente di denaro o dati: **riaggancia e richiama** su un numero che conosci.
- Nessuna richiesta legittima vieta di verificare prima.

## Dettagli tecnici
- Firma Ed25519 sulla stringa `payload_json` (contiene manifest, nome, data, fingerprint). Il file firmato è un JSON con
  `payload_json`, `signature` (base64), `public_key_pem`.
- Impronta dell'immagine `box16-v1`: media per area su griglia 17×16 di luminanza, 256 bit; identica bit per bit in Python
  e nel browser (`tests/web_core_test.mjs` lo verifica), resiste a ridimensionamento e ricompressione.
- Fingerprint = primi 32 caratteri esadecimali dello SHA-256 della chiave pubblica.

## Limiti di questa versione
CLI, modulo Python, scheda "Firma" dell'app e verificatore web funzionanti e testati. Nel browser si verifica soltanto
(le chiavi private non si gestiscono in una pagina web). Il registro è una pagina statica che pubblichi tu: non esiste
un registro centrale, ed è voluto — ognuno è la fonte della propria chiave. Nessuna garanzia contro nessun modello di AI.
