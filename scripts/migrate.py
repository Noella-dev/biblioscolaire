import oracledb as cx_Oracle
from cassandra.cluster import Cluster
import json, os, csv
from datetime import datetime

ORACLE_CONFIG = {
    'user':     os.environ.get('ORACLE_USER', ''),
    'password': os.environ.get('ORACLE_PWD',  ''),
    'dsn':      os.environ.get('ORACLE_DSN',  '')
}
CASSANDRA_KEYSPACE = 'bibliotheque_scolaire'

def log(msg, level='INFO'):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [{level}] {msg}")

def export_oracle():
    log("Connexion à Oracle...")
    conn = cx_Oracle.connect(**ORACLE_CONFIG)
    cur  = conn.cursor()
    data = {}
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

    # Creer dossier exports
    os.makedirs('exports', exist_ok=True)

    for table in ['etudiants', 'livres', 'emprunts']:
        cur.execute(f"SELECT * FROM {table}")
        cols = [d[0].lower() for d in cur.description]
        rows = cur.fetchall()
        data[table] = [dict(zip(cols, row)) for row in rows]
        log(f"  ✓ {table} : {len(data[table])} lignes exportées")

        # Export CSV
        csv_file = f"exports/{table}_{timestamp}.csv"
        with open(csv_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=cols)
            writer.writeheader()
            writer.writerows(data[table])
        log(f"  ✓ CSV sauvegardé : {csv_file}")

    cur.close(); conn.close()

    # Export JSON (toutes les tables dans un seul fichier)
    json_file = f"exports/backup_oracle_{timestamp}.json"
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log(f"✓ Backup JSON sauvegardé : {json_file}")

    return data

def prepare_cassandra():
    log("Préparation de Cassandra...")
    cluster = Cluster(['localhost'], port=9042)
    session = cluster.connect()
    session.execute(f"""
        CREATE KEYSPACE IF NOT EXISTS {CASSANDRA_KEYSPACE}
        WITH replication = {{'class':'SimpleStrategy','replication_factor':1}}
    """)
    session.set_keyspace(CASSANDRA_KEYSPACE)
    session.execute("DROP TABLE IF EXISTS etudiants")
    session.execute("CREATE TABLE IF NOT EXISTS etudiants (id INT PRIMARY KEY, nom TEXT, matricule INT, classe TEXT)")
    session.execute("CREATE TABLE IF NOT EXISTS livres (id INT PRIMARY KEY, titre TEXT, auteur TEXT, genre TEXT, annee INT, stock INT)")
    session.execute("CREATE TABLE IF NOT EXISTS emprunts (id INT PRIMARY KEY, etudiant_id INT, livre_id INT, date_emprunt TEXT, date_retour_prevue TEXT, date_retour_reelle TEXT, statut TEXT)")
    log("✓ Keyspace et tables Cassandra prêts")
    return session, cluster

def import_table(session, table, data, insert_fn):
    ok = err = 0
    for row in data:
        try:
            insert_fn(session, row); ok += 1
        except Exception as e:
            err += 1; log(f"  ✗ {table} id={row.get('id')} : {e}", 'ERROR')
    log(f"  {table} : {ok} insérés, {err} erreurs")
    return ok, err

def run():
    print("\n" + "="*55)
    print("  MIGRATION : Oracle → Cassandra")
    print("  Tables : ETUDIANTS, LIVRES, EMPRUNTS")
    print("  Export : JSON + CSV")
    print("="*55)

    data = export_oracle()
    session, cluster = prepare_cassandra()

    log("\nImport des données dans Cassandra...")

    import_table(session, 'etudiants', data['etudiants'], lambda s,r:
        s.execute("INSERT INTO etudiants (id,nom,matricule,classe) VALUES (%s,%s,%s,%s)",
                  (int(r['id']), r['nom'], int(r['matricule']), r['classe'])))

    import_table(session, 'livres', data['livres'], lambda s,r:
        s.execute("INSERT INTO livres (id,titre,auteur,genre,annee,stock) VALUES (%s,%s,%s,%s,%s,%s)",
                  (int(r['id']), r['titre'], r['auteur'], r.get('genre',''),
                   int(r['annee']) if r.get('annee') else None,
                   int(r['stock']) if r.get('stock') else 0)))

    import_table(session, 'emprunts', data['emprunts'], lambda s,r:
        s.execute("INSERT INTO emprunts (id,etudiant_id,livre_id,date_emprunt,date_retour_prevue,date_retour_reelle,statut) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                  (int(r['id']), int(r['etudiant_id']), int(r['livre_id']),
                   str(r.get('date_emprunt','')), str(r.get('date_retour_prevue','')),
                   str(r.get('date_retour_reelle','')) if r.get('date_retour_reelle') else '',
                   r.get('statut','en_cours'))))

    # Vérification
    log("\nVérification de l'intégrité...")
    all_ok = True
    for table in ['etudiants','livres','emprunts']:
        nb  = len(list(session.execute(f"SELECT id FROM {table}")))
        src = len(data[table])
        status = "✅" if nb == src else "⚠️"
        if nb != src: all_ok = False
        log(f"  {status} {table} : Oracle={src}, Cassandra={nb}")

    cluster.shutdown()

    print("\n" + "="*55)
    if all_ok:
        print("   MIGRATION RÉUSSIE À 100% !")
    else:
        print("    MIGRATION PARTIELLE — vérifiez les erreurs")
    print("  Fichiers exportés dans le dossier : exports/")
    print("  Lancez maintenant : ACTIVE_DB=cassandra python app.py")
    print("="*55 + "\n")

if __name__ == '__main__':
    run()
