# mini_serv — tester complet

Tester pour l'exam rank 06 (42), avec 10 tests dont un Test 9 qui reproduit le
scénario du stress test de l'examen (le fameux test qui plante sur les Dell).

## Contenu

```
mini_serv/
├── mini_serv.c       # Le serveur (version corrigée avec afds + exclusion sockfd)
├── tester.py         # 10 tests Python
├── run.sh            # Lanceur bash
├── stress_dell.sh    # Simule l'environnement Dell (buffers TCP réduits)
└── README.md         # Ce fichier
```

## Utilisation rapide

```bash
chmod +x run.sh tester.py
./run.sh                 # Lance tous les tests sur le port 9897 par défaut
./run.sh 8080            # Spécifie un port
python3 tester.py 8080   # Sans le wrapper bash
```

## Les 10 tests

| # | Nom | Ce qui est vérifié |
|---|-----|---------------------|
| 1 | Argument validation | `./mini_serv` sans port → stderr + exit 1 |
| 2 | Server accepts | Une connexion simple aboutit |
| 3 | Arrival notification | `"server: client N just arrived\n"` envoyé aux autres |
| 4 | Single-line broadcast | Le message arrive aux autres avec préfixe `client N: ` |
| 5 | Departure notification | `"server: client N just left\n"` à la déconnexion |
| 6 | Multi-line message | `"a\nb\nc\n"` → chaque ligne préfixée séparément |
| 7 | Partial message | Bufferisation jusqu'au `\n` complet |
| 8 | IDs no recycle | Après déconnexion d'un client, le suivant prend `count+1`, pas un id recyclé |
| 9 | **STRESS test** | Reproduction de l'examen : observers + lazy clients + 400 transients |
| 10 | No FD leak | 100 connexions/déconnexions, vérifie `/proc/<pid>/fd` |

## Le Test 9 en détail

Le Test 9 reproduit le scénario qui fait planter beaucoup d'étudiants sur les
nouvelles machines Dell :

1. **2 observers** : restent connectés et vérifient le flux de broadcast.
2. **2 lazy clients** : se connectent mais ne lisent jamais (ils remplissent
   leur buffer kernel). Le sujet exige que le serveur ne les déconnecte PAS.
3. **400 transient clients** : connect, send `"hello-N\n"`, disconnect, en
   rapide succession.

Le test vérifie ensuite que **chaque observer a reçu, dans l'ordre, les 1200
lignes attendues** (400 arrivals + 400 messages + 400 departures pour les
transients), plus que les lazy clients sont toujours vivants.

### Pourquoi ce test détecte le bug `wfds`

Quand un client (lazy) ne lit pas, son buffer kernel se remplit. Avec
l'implémentation buggée qui itère sur `wfds`, le serveur cesse de l'inclure
dans les broadcasts dès que son buffer est plein. Mais sous pression :
les autres clients aussi peuvent temporairement sortir de `wfds` → des
messages sautent → des observers ratent des lignes → le test échoue.

Avec l'implémentation corrigée (`afds`), le serveur tente `send` sur tous les
clients enregistrés. Le kernel accepte ce qui rentre, ignore le reste. Aucune
ligne ne se perd côté observers.

## Simuler l'environnement Dell sur ton laptop

Sur ta machine, les buffers TCP par défaut sont sans doute généreux et le bug
`wfds` peut rester dormant. Pour reproduire les conditions de l'examen :

```bash
sudo ./stress_dell.sh
```

Ce script réduit temporairement `net.core.wmem_default` et `net.ipv4.tcp_wmem`
à des valeurs proches de celles des Dell, lance le tester, puis restaure les
valeurs originales.

## Interprétation des résultats

- **10/10 PASS** : code prêt, tu peux passer l'examen sereinement.
- **T9 fail** : le bug `wfds` ou un problème de format. Vérifie la fonction
  `notify` et les chaînes de format.
- **T10 fail** : fuite de fd. Vérifie que `close()` et `FD_CLR` sont appelés
  à chaque déconnexion.
- **T1-T8 fail** : bug logique simple. Lis le détail du diff.

## Notes

- Le tester compile avec `cc -Wall -Wextra -Werror`. Aucun warning n'est toléré.
- Les ports utilisés sont aléatoires (par défaut 9897). Change si conflit.
- Sur macOS, `/proc/<pid>/fd` n'existe pas, T10 fait un fallback moins strict.
