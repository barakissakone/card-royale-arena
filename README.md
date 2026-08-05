# 🃏 Le Cercle — Plateforme de Black-Jack (Django & Infra)

Une table de black-jack multijoueur jouable dans le navigateur : Django pour le
moteur de jeu et l'ORM, PostgreSQL pour la persistance, Redis pour le cache et
les sessions, le tout conteneurise avec Docker Compose.

![Statut CI](https://img.shields.io/badge/CI-GitHub%20Actions-2b3137)
![Django](https://img.shields.io/badge/Django-5.2%20LTS-0C4B33)
![Licence pedagogique](https://img.shields.io/badge/usage-p%C3%A9dagogique-8a6f3b)

## 1. Presentation & en-tete

| | |
|---|---|
| **Jeu implemente** | Black-Jack (Vingt-et-un simplifie) avec carte speciale **Fou/Joker**, croupier automatique |
| **Regles retenues** | Chaque joueur recoit 2 cartes, tire ou reste a tour de role. Un Fou tire en cours de manche demande de choisir sa valeur (1 ou 10 points). Le croupier tire automatiquement jusqu'a 17. Le plus proche de 21 sans depasser remporte la mise (mise doublee), egalite = mise remboursee. |
| **Fonctionnalites sociales** | Salons avec code d'invitation (`ROYAL-12345`), classement des joueurs, tutoriel interactif anime avant la premiere partie |
| **Stack** | Django 5.2 LTS · Python 3.11 · PostgreSQL 16 · Redis 7 · Docker Compose · Gunicorn |

> Ajoutez ici la capture d'ecran de la table (`docs/capture-table.png`) une fois
> le projet lance localement.

## 2. Guide de demarrage rapide

```bash
git clone <url-du-depot>
cd cardgame

# 1. Configurer l'environnement
cp .env.example .env
# -> editez .env : SECRET_KEY et POSTGRES_PASSWORD au minimum

# 2. Construire et lancer toute l'infrastructure
docker compose up --build

# 3. Dans un second terminal : creer un compte administrateur
docker compose exec web python manage.py createsuperuser
```

L'application est servie sur **http://localhost:8000/**. L'administration
Django (gestion des cartes, parties, joueurs) est sur **/admin/**.

Les migrations (y compris la donnee de seed des 52 cartes) sont appliquees
automatiquement au demarrage du conteneur `web` par `entrypoint.sh`.

### Lancer les tests

```bash
docker compose exec web python manage.py test game -v 2
```

### Developpement sans Docker

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate      # utilise SQLite par defaut si POSTGRES_HOST n'est pas defini
python manage.py runserver
```

### Deploiement sur Render

Le projet inclut un `render.yaml` (Blueprint Render) qui provisionne automatiquement
le service web, une base PostgreSQL managee et une instance Redis, deja relies
entre eux.

1. Poussez ce depot sur GitHub/GitLab.
2. Sur [render.com](https://render.com) : **New +** -> **Blueprint**, puis
   selectionnez le depot. Render detecte `render.yaml` tout seul.
3. Validez la creation : les 3 ressources (`card-royale-arena`,
   `card-royale-cache`, `card-royale-db`) se construisent automatiquement.
4. Une fois le deploiement termine, ouvrez l'URL `https://card-royale-arena.onrender.com`
   (ou le nom que Render lui a donne).
5. Creez un compte administrateur via le Shell Render (onglet **Shell** du
   service web) :
   ```bash
   python manage.py createsuperuser
   ```

`SECRET_KEY` est genere automatiquement par Render (jamais ecrit en clair dans
le depot), et `DATABASE_URL` / `REDIS_URL` sont injectes directement par
Render via les references du Blueprint. Le nom d'hote public
(`RENDER_EXTERNAL_HOSTNAME`) est detecte automatiquement par `settings.py` et
ajoute a `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` - aucune configuration
manuelle necessaire.

**A savoir** : les plans gratuits Render (web, base de donnees, Redis) ont des
limites (mise en veille apres inactivite, base de donnees a duree limitee) —
verifiez les conditions actuelles sur la page tarifs de Render avant un rendu
important.

## 3. Architecture logicielle

### 3.1 Modele de donnees (ERD)

```mermaid
erDiagram
    USER ||--o| PROFILE : possede
    USER ||--o{ PLAYER : joue
    USER ||--o{ GAMESESSION : heberge
    GAMESESSION ||--o{ PLAYER : rassemble
    GAMESESSION ||--|| DECK : possede
    GAMESESSION ||--o{ MOVELOG : journalise
    PLAYER ||--o{ MOVELOG : effectue
    CARD ||--o{ MOVELOG : reference

    PROFILE {
        int parties_jouees
        int victoires
        int defaites
        int jetons
    }
    GAMESESSION {
        string statut
        int tour_actuel
        json main_croupier
        int croupier_score
        bool croupier_saute
    }
    DECK {
        json cartes_restantes
        json cartes_defaussees
    }
    PLAYER {
        int position
        json main
        int score
        bool a_saute
        bool reste
        string resultat
    }
    CARD {
        string suit
        string rank
    }
    MOVELOG {
        string action
        datetime horodatage
    }
```

### 3.2 Machine a etats de la partie

```mermaid
stateDiagram-v2
    [*] --> EN_ATTENTE : creer_partie()
    EN_ATTENTE --> EN_ATTENTE : rejoindre_partie()
    EN_ATTENTE --> EN_COURS : demarrer_partie() [hote uniquement]
    EN_COURS --> EN_COURS : tirer() / rester() [joueur suivant]
    EN_COURS --> EN_COURS : jouer_tour_croupier() [tous les joueurs ont joue]
    EN_COURS --> TERMINEE : determiner_gagnants()
    TERMINEE --> [*]
```

### 3.3 Organisation du code (SRP)

```
game/
  models.py        -> Profile, Card, Deck, GameSession, Player, MoveLog
  game_engine.py    -> toute la logique metier (melange, tour, score, gagnant)
  views.py          -> traduction HTTP <-> GameEngine, aucune regle de jeu ici
  signals.py        -> creation automatique du Profil a l'inscription
  templates/game/    -> gabarits DTL (table, salon, auth)
static/game/
  css/tokens.css     -> variables de design (couleurs, typo, espacements)
  css/components.css -> atomes & molecules (boutons, cartes, badges, panels)
  css/table.css       -> organisme signature : la table de jeu ovale
  js/game.js          -> actions AJAX (tirer/rester) + rafraichissement discret
```

Le moteur de jeu (`game_engine.py`) ne connait rien de HTTP ; les vues ne
contiennent aucune regle de black-jack. Toute action invalide (jouer hors
tour, redemarrer une partie en cours...) leve `ActionInterdite`, capturee par
la vue et traduite en message d'erreur ou en reponse JSON 400.

## 4. Choix UI/UX & Design Tokens

**Direction** : l'univers d'un cercle de jeu feutre plutot qu'un dashboard SaaS
generique — drap vert profond, rail en laiton, cartes ivoire.

- **Palette** (`tokens.css`) : `--felt-900 #0B3D2E`, `--ink-950 #0C1210`,
  `--parchment-50 #F3ECDC`, `--brass-500 #C6A15B`, `--burgundy-600 #7A2333`.
- **Typographie** : *Fraunces* (titres, ambiance signaletique de casino),
  *Inter* (interface), *Space Mono* (scores, jetons — traitement chiffre).
- **Signature** : la table elle-meme, un ovale en CSS pur (degrade radial +
  masque pour le rail en laiton) avec le croupier en haut et les joueurs
  disposes sur l'arc inferieur — c'est l'element dont la plateforme se
  souviendra, pas une bannière marketing.
- **Atomic Design** : atomes (`.card-unit`, `.badge`, `.btn`), molecules
  (`.main-cartes`, `.siege`, `.deck-stack`), organismes (`.table-oval`,
  `.navbar`, la liste de parties du salon).
- **Accessibilite** : focus clavier visible (`:focus-visible`), animations
  desactivees via `prefers-reduced-motion`, contrastes verifies sur fond sombre.

## 5. Securite

- Toute regle de jeu est validee cote serveur dans `GameEngine` (impossible de
  gagner en modifiant la requete client : le score et la main ne sont jamais
  envoyes par le client, uniquement recalcules serveur).
- CSRF actif sur tous les formulaires et les appels AJAX (`X-CSRFToken`).
- Sessions Django ; bascule automatique vers le cache Redis en production
  (`SESSION_ENGINE = django.contrib.sessions.backends.cache`).
- Conteneur `web` execute sous utilisateur non-root (voir `Dockerfile`).
- `SECRET_KEY`, mots de passe PostgreSQL, hosts autorises : tous externalises
  dans `.env` (jamais committe, voir `.gitignore`).

## 6. Journal d'architecture & auto-evaluation

- **Difficulte ORM** : representer une "main" de cartes tout en gardant `Card`
  comme table de reference partagee (et non recreee par partie) a demande de
  stocker les mains sous forme de listes d'identifiants (`JSONField`) plutot
  que des M2M classiques, pour eviter la duplication et simplifier le
  melange/pioche atomique dans `Deck`.
- **Machine a etats** : centraliser toutes les transitions dans
  `GameEngine` (plutot que dans les vues) a permis de tester la logique de
  tour et de fin de partie independamment du HTTP (voir `tests.py`).
- **Ace a 11/1** : le calcul de score le plus delicat ; couvert par des tests
  dedies (`ScoringTests`) plutot que suppose correct.
- **Pistes d'amelioration** : notifications en temps reel (WebSocket / Django
  Channels) plutot que le rafraichissement discret actuel ; mises en jetons
  reelles avec historique de transactions ; support de plusieurs jeux
  (Bataille, Uno) en reutilisant le meme `Deck`/`Card`.

## 7. Fiche de conformite (auto-controle)

- [x] `docker compose up --build` demarre l'application avec PostgreSQL et Redis
- [x] Boucle de jeu complete jouable (distribution -> tours -> fin -> score)
- [x] Code metier redige manuellement, `game_engine.py` isole des vues
- [x] 21 tests automatises (unitaires + integration), CI GitHub Actions au vert
- [x] Lint (`ruff`) et formatage (`black`) sans erreur
