# Note di rilascio

Un file `vX.Y.Z.md` per ogni versione stabile, scritto a mano **nella stessa PR** che alza
`softwareVersion` in `publiccode.yml`. Lo controlla `scripts/release-notes.sh`:

- sulla PR e in merge queue (`publiccode-validate.yml`): le note della versione di `publiccode.yml` devono esistere;
- su un tag `vX.Y.Z` (`release.yml`, prima di costruire): senza note il tag non pubblica nulla;
- dopo la pubblicazione `release.yml` crea (o aggiorna) la release GitHub con queste note e i digest
  firmati delle tre immagini. "Latest" su GitHub solo per il tag stabile più alto, come `:latest`.

I tag pre-release `vX.Y.Z-rc.N` (collaudo) non richiedono note.

## Modello

```markdown
# vX.Y.Z

Una riga: cosa cambia per chi gestisce un'istanza.

## Changelog

### Novità
- …

### Correzioni
- …

### Sicurezza
- Correzioni di sicurezza, dipendenze con advisory, hardening (con numero di PR).
  Se non ce ne sono: «Nessuna modifica di sicurezza.» (la sezione non può restare vuota).

## Al primo aggiornamento
- Azioni richieste a chi aggiorna (variabili nuove, migrazioni, ri-validazione AgID del metadata SPID).
  Se nessuna: «Nessuna azione richiesta.»
```

Obbligatori: `## Changelog` e `### Sicurezza` non vuota. Il resto è libero.
