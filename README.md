# BiblioScolaire — Migration Oracle → Cassandra

> Projet de migration de base de données relationnelle (Oracle 18c XE) vers une base NoSQL (Apache Cassandra 4.1), avec une interface web Flask en Python.

---

## Objectif du projet

Démontrer comment migrer une base de données d'un système relationnel **Oracle** vers un système NoSQL **Cassandra**, en conservant exactement la même application web Flask. Seule la base de données change,l'interface reste identique.

---

## Prérequis

### Conteneurs Podman

| Conteneur | Image | Port |
|-----------|-------|------|
| `oracle-18c-xe` | `container-registry.oracle.com/database/express:18.4.0-xe` | `1521` |
| `cassandra-4-1` | `docker.io/library/cassandra:4.1` | `9042` |


##  Installation et lancement

### 1. Démarrer les conteneurs Podman

```bash
# Démarrer Oracle
podman start oracle-18c-xe

# Démarrer Cassandra
podman start cassandra-4-1

### 3. Créer et activer l'environnement virtuel

```bash
python -m venv migration_venv
source migration_venv/bin/activate       
```

### 2. Installer les dépendances

```bash
pip install -r requirements.txt
```

### 3. Lancer l'application avec Oracle

```bash
ACTIVE_DB=oracle python app.py
```

### 4. Initialiser la base de données Oracle

Ouvrir dans le navigateur :
```
http://localhost:5000/api/init_oracle
```

### 7. Accéder à l'application

```
http://localhost:5000
```

---

## Procédure de migration Oracle → Cassandra

### Étape 1 — Lancer le script de migration

```bash
python scripts/migrate.py
```

Le script effectue automatiquement :
1. **Export** des 3 tables Oracle en mémoire
2. **Backup** JSON complet dans `exports/`
3. **Export CSV** de chaque table dans `exports/`
4. **Création** du keyspace et des tables dans Cassandra
5. **Import** des données dans Cassandra
6. **Vérification** de l'intégrité (Oracle vs Cassandra)

### Étape 2 — Fichiers générés dans `exports/`

```
exports/
├── backup_oracle_YYYYMMDD_HHMMSS.json   # Toutes les tables en JSON
├── etudiants_YYYYMMDD_HHMMSS.csv        # Table étudiants en CSV
├── livres_YYYYMMDD_HHMMSS.csv           # Table livres en CSV
└── emprunts_YYYYMMDD_HHMMSS.csv         # Table emprunts en CSV
```

### Étape 3 — Basculer vers Cassandra

```bash
# Arrêter Flask (CTRL+C) puis relancer avec Cassandra
ACTIVE_DB=cassandra python app.py
```

L'application affiche maintenant le badge **CASSANDRA** — même interface, mêmes données !

---

## Fonctionnalités de l'application

| Page | URL | Description |
|------|-----|-------------|
| Dashboard | `/` | Statistiques générales |
| Étudiants | `/etudiants` | Liste, ajout, suppression |
| Livres | `/livres` | Catalogue, ajout, suppression |
| Emprunts | `/emprunts` | Suivi avec jointures, retour de livre |
| Migration | `/migration` | Guide et statut des bases |

### API interne

| Endpoint | Description |
|----------|-------------|
| `GET /api/status` | Statut des connexions Oracle et Cassandra |
| `GET /api/init_oracle` | Initialise les tables et données Oracle |
| `GET /api/init_cassandra` | Initialise le keyspace Cassandra |

---

## Dépendances Python

```
flask>=2.3
oracledb>=1.4
cassandra-driver>=3.28
```

---

## Différences Oracle vs Cassandra

| Critère | Oracle (Relationnel) | Cassandra (NoSQL) |
|---------|---------------------|-------------------|
| Schéma | Fixe, SQL | Flexible, CQL |
| Transactions | ACID complètes | Eventual consistency |
| Jointures | Oui (JOIN) | Non (dénormalisation) |
| Scalabilité | Verticale | Horizontale (distribué) |
| Clé primaire | Auto-séquencée | Partition key obligatoire |
| Idéal pour | Données relationnelles | Gros volumes distribués |

---

