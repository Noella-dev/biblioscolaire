from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
import oracledb as cx_Oracle
from cassandra.cluster import Cluster
import os
from datetime import datetime, date

app = Flask(__name__)
app.secret_key = 'biblio_scolaire_secret_2026'

ORACLE_CONFIG = {
    'user':     os.environ.get('ORACLE_USER', ''),
    'password': os.environ.get('ORACLE_PWD',  ''),
    'dsn':      os.environ.get('ORACLE_DSN',  '')
}
CASSANDRA_KEYSPACE = 'bibliotheque_scolaire'
ACTIVE_DB = os.environ.get('ACTIVE_DB', 'oracle')


def get_oracle_conn():
    return cx_Oracle.connect(
        user=ORACLE_CONFIG['user'],
        password=ORACLE_CONFIG['password'],
        dsn=ORACLE_CONFIG['dsn']
    )

def get_cassandra_session():
    cluster = Cluster(['localhost'], port=9042)
    session = cluster.connect(CASSANDRA_KEYSPACE)
    return session, cluster

def fmt_date(d):
    if d is None: return ''
    if isinstance(d, (date, datetime)): return d.strftime('%Y-%m-%d')
    return str(d)

def next_id_oracle(cur, table):
    cur.execute(f"SELECT NVL(MAX(id), 0) + 1 FROM {table}")
    return cur.fetchone()[0]


#____________ INITIALISATION ORACLE _________________________

def init_oracle():
    try:
        conn = get_oracle_conn()
        cur = conn.cursor()

        for table in ['EMPRUNTS', 'LIVRES', 'ETUDIANTS']:
            cur.execute(f"""
                BEGIN
                    EXECUTE IMMEDIATE 'DROP TABLE {table} CASCADE CONSTRAINTS';
                EXCEPTION WHEN OTHERS THEN
                    IF SQLCODE != -942 THEN RAISE; END IF;
                END;
            """)

        cur.execute("""
            CREATE TABLE etudiants (
                id        NUMBER PRIMARY KEY,
                nom       VARCHAR2(100) NOT NULL,
                matricule NUMBER        NOT NULL UNIQUE,
                classe    VARCHAR2(50)  NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE livres (
                id     NUMBER PRIMARY KEY,
                titre  VARCHAR2(200) NOT NULL,
                auteur VARCHAR2(100) NOT NULL,
                genre  VARCHAR2(50),
                annee  NUMBER(4),
                stock  NUMBER DEFAULT 1
            )
        """)
        cur.execute("""
            CREATE TABLE emprunts (
                id                  NUMBER PRIMARY KEY,
                etudiant_id         NUMBER NOT NULL,
                livre_id            NUMBER NOT NULL,
                date_emprunt        DATE DEFAULT SYSDATE,
                date_retour_prevue  DATE NOT NULL,
                date_retour_reelle  DATE,
                statut              VARCHAR2(20) DEFAULT 'en_cours',
                CONSTRAINT fk_etudiant FOREIGN KEY (etudiant_id) REFERENCES etudiants(id),
                CONSTRAINT fk_livre    FOREIGN KEY (livre_id)    REFERENCES livres(id),
                CONSTRAINT chk_statut  CHECK (statut IN ('en_cours','rendu','retard'))
            )
        """)

        etudiants = [
            (1, 'Rakoto Jean',     20240001, 'Terminale C'),
            (2, 'Rasoa Marie',     20240002, 'Terminale A'),
            (3, 'Andry Paul',      20240003, '1ère C'),
            (4, 'Hanta Noëlla',    20240004, '1ère A'),
            (5, 'Feno Christophe', 20240005, '2nde'),
        ]
        cur.executemany(
            "INSERT INTO etudiants (id, nom, matricule, classe) VALUES (:1,:2,:3,:4)",
            etudiants
        )

        livres = [
            (1,  'Le Petit Prince',       'Antoine de Saint-Exupéry', 'Roman',        1943, 3),
            (2,  'Les Misérables',         'Victor Hugo',              'Roman',        1862, 2),
            (3,  'Madame Bovary',          'Gustave Flaubert',         'Roman',        1857, 2),
            (4,  "L'Étranger",            'Albert Camus',             'Roman',        1942, 4),
            (5,  'Germinal',              'Émile Zola',               'Roman',        1885, 1),
            (6,  'Candide',               'Voltaire',                 'Conte',        1759, 5),
            (7,  'Introduction aux BDD',  'C.J. Date',                'Informatique', 2004, 3),
            (8,  'Algorithmes en Python', 'T. Cormen',                'Informatique', 2009, 2),
            (9,  'Algèbre Linéaire',      'Gilbert Strang',           'Mathématiques',2016, 2),
            (10, 'Notre-Dame de Paris',   'Victor Hugo',              'Roman',        1831, 1),
        ]
        cur.executemany(
            "INSERT INTO livres (id, titre, auteur, genre, annee, stock) VALUES (:1,:2,:3,:4,:5,:6)",
            livres
        )

        emprunts = [
            (1, 1, 7, date(2024,3,1),  date(2024,3,15), date(2024,3,14), 'rendu'),
            (2, 2, 1, date(2024,3,5),  date(2024,3,19), None,            'en_cours'),
            (3, 3, 8, date(2024,3,8),  date(2024,3,22), None,            'en_cours'),
            (4, 4, 4, date(2024,2,20), date(2024,3,6),  None,            'retard'),
            (5, 5, 6, date(2024,3,10), date(2024,3,24), date(2024,3,20), 'rendu'),
        ]
        cur.executemany("""
            INSERT INTO emprunts
                (id, etudiant_id, livre_id, date_emprunt, date_retour_prevue, date_retour_reelle, statut)
            VALUES (:1,:2,:3,:4,:5,:6,:7)
        """, emprunts)

        conn.commit(); cur.close(); conn.close()
        return True, "Oracle initialisé : 3 tables créées, données insérées."
    except Exception as e:
        return False, str(e)


# __________INITIALISATION CASSANDRA__________________________

def init_cassandra():
    try:
        cluster = Cluster(['localhost'], port=9042)
        session = cluster.connect()
        session.execute(f"""
            CREATE KEYSPACE IF NOT EXISTS {CASSANDRA_KEYSPACE}
            WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}}
        """)
        session.set_keyspace(CASSANDRA_KEYSPACE)
        session.execute("""
            CREATE TABLE IF NOT EXISTS etudiants (
                id INT PRIMARY KEY, nom TEXT, matricule INT, classe TEXT
            )
        """)
        session.execute("""
            CREATE TABLE IF NOT EXISTS livres (
                id INT PRIMARY KEY, titre TEXT, auteur TEXT, genre TEXT, annee INT, stock INT
            )
        """)
        session.execute("""
            CREATE TABLE IF NOT EXISTS emprunts (
                id INT PRIMARY KEY, etudiant_id INT, livre_id INT,
                date_emprunt TEXT, date_retour_prevue TEXT,
                date_retour_reelle TEXT, statut TEXT
            )
        """)
        cluster.shutdown()
        return True, "Cassandra initialisé avec succès"
    except Exception as e:
        return False, str(e)


# ____________ ETUDIANTS CRUD ________________________

def get_all_etudiants():
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("SELECT id, nom, matricule, classe FROM etudiants ORDER BY id")
            rows = cur.fetchall(); cur.close(); conn.close()
            return [{'id':r[0],'nom':r[1],'matricule':r[2],'classe':r[3]} for r in rows], None
        except Exception as e: return [], str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            rows = session.execute("SELECT id, nom, matricule, classe FROM etudiants")
            cluster.shutdown()
            return [{'id':r.id,'nom':r.nom,'matricule':r.matricule,'classe':r.classe} for r in rows], None
        except Exception as e: return [], str(e)

def add_etudiant(nom, matricule, classe):
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            new_id = next_id_oracle(cur, 'etudiants')
            cur.execute("INSERT INTO etudiants (id,nom,matricule,classe) VALUES (:1,:2,:3,:4)",
                        (new_id, nom, int(matricule), classe))
            conn.commit(); cur.close(); conn.close(); return True, None
        except Exception as e: return False, str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            max_id = (session.execute("SELECT MAX(id) FROM etudiants").one()[0] or 0)
            session.execute("INSERT INTO etudiants (id,nom,matricule,classe) VALUES (%s,%s,%s,%s)",
                            (max_id+1, nom, int(matricule), classe))
            cluster.shutdown(); return True, None
        except Exception as e: return False, str(e)

def delete_etudiant(eid):
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("DELETE FROM emprunts WHERE etudiant_id=:1", (eid,))
            cur.execute("DELETE FROM etudiants WHERE id=:1", (eid,))
            conn.commit(); cur.close(); conn.close(); return True, None
        except Exception as e: return False, str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            session.execute("DELETE FROM etudiants WHERE id=%s", (int(eid),))
            cluster.shutdown(); return True, None
        except Exception as e: return False, str(e)


# ______________ LIVRES CRUD ____________________________

def get_all_livres():
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("SELECT id, titre, auteur, genre, annee, stock FROM livres ORDER BY id")
            rows = cur.fetchall(); cur.close(); conn.close()
            return [{'id':r[0],'titre':r[1],'auteur':r[2],'genre':r[3],'annee':r[4],'stock':r[5]} for r in rows], None
        except Exception as e: return [], str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            rows = session.execute("SELECT id, titre, auteur, genre, annee, stock FROM livres")
            cluster.shutdown()
            return [{'id':r.id,'titre':r.titre,'auteur':r.auteur,'genre':r.genre,'annee':r.annee,'stock':r.stock} for r in rows], None
        except Exception as e: return [], str(e)

def add_livre(titre, auteur, genre, annee, stock):
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            new_id = next_id_oracle(cur, 'livres')
            cur.execute("INSERT INTO livres (id,titre,auteur,genre,annee,stock) VALUES (:1,:2,:3,:4,:5,:6)",
                        (new_id, titre, auteur, genre, int(annee), int(stock)))
            conn.commit(); cur.close(); conn.close(); return True, None
        except Exception as e: return False, str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            max_id = (session.execute("SELECT MAX(id) FROM livres").one()[0] or 0)
            session.execute("INSERT INTO livres (id,titre,auteur,genre,annee,stock) VALUES (%s,%s,%s,%s,%s,%s)",
                            (max_id+1, titre, auteur, genre, int(annee), int(stock)))
            cluster.shutdown(); return True, None
        except Exception as e: return False, str(e)

def delete_livre(lid):
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("DELETE FROM emprunts WHERE livre_id=:1", (lid,))
            cur.execute("DELETE FROM livres WHERE id=:1", (lid,))
            conn.commit(); cur.close(); conn.close(); return True, None
        except Exception as e: return False, str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            session.execute("DELETE FROM livres WHERE id=%s", (int(lid),))
            cluster.shutdown(); return True, None
        except Exception as e: return False, str(e)


#_________________EMPRUNTS CRUD ___________________________________

def get_all_emprunts():
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("""
                SELECT em.id, e.nom, e.matricule, l.titre,
                       TO_CHAR(em.date_emprunt,'DD/MM/YYYY'),
                       TO_CHAR(em.date_retour_prevue,'DD/MM/YYYY'),
                       TO_CHAR(em.date_retour_reelle,'DD/MM/YYYY'),
                       em.statut
                FROM emprunts em
                JOIN etudiants e ON e.id = em.etudiant_id
                JOIN livres    l ON l.id = em.livre_id
                ORDER BY em.id
            """)
            rows = cur.fetchall(); cur.close(); conn.close()
            return [{'id':r[0],'etudiant':r[1],'matricule':r[2],'titre':r[3],
                     'date_emprunt':r[4],'date_retour_prevue':r[5],
                     'date_retour_reelle':r[6] or '—','statut':r[7]} for r in rows], None
        except Exception as e: return [], str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            emp_rows = list(session.execute("SELECT * FROM emprunts"))
            etudiants = {r.id: r for r in session.execute("SELECT id,nom,matricule FROM etudiants")}
            livres    = {r.id: r for r in session.execute("SELECT id,titre FROM livres")}
            result = []
            for em in emp_rows:
                etu = etudiants.get(em.etudiant_id)
                liv = livres.get(em.livre_id)
                result.append({'id':em.id,'etudiant':etu.nom if etu else '?',
                    'matricule':etu.matricule if etu else '?','titre':liv.titre if liv else '?',
                    'date_emprunt':em.date_emprunt,'date_retour_prevue':em.date_retour_prevue,
                    'date_retour_reelle':em.date_retour_reelle or '—','statut':em.statut})
            cluster.shutdown(); return result, None
        except Exception as e: return [], str(e)

def add_emprunt(etudiant_id, livre_id, date_retour_prevue):
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("SELECT stock FROM livres WHERE id=:1", (livre_id,))
            row = cur.fetchone()
            if not row or row[0] < 1:
                cur.close(); conn.close()
                return False, "Stock insuffisant pour ce livre."
            new_id = next_id_oracle(cur, 'emprunts')
            cur.execute("""
                INSERT INTO emprunts (id,etudiant_id,livre_id,date_emprunt,date_retour_prevue,statut)
                VALUES (:1,:2,:3,SYSDATE,TO_DATE(:4,'YYYY-MM-DD'),'en_cours')
            """, (new_id, int(etudiant_id), int(livre_id), date_retour_prevue))
            cur.execute("UPDATE livres SET stock=stock-1 WHERE id=:1", (livre_id,))
            conn.commit(); cur.close(); conn.close(); return True, None
        except Exception as e: return False, str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            max_id = (session.execute("SELECT MAX(id) FROM emprunts").one()[0] or 0)
            session.execute("""
                INSERT INTO emprunts (id,etudiant_id,livre_id,date_emprunt,date_retour_prevue,statut)
                VALUES (%s,%s,%s,%s,%s,%s)
            """, (max_id+1, int(etudiant_id), int(livre_id),
                  datetime.now().strftime('%Y-%m-%d'), date_retour_prevue, 'en_cours'))
            cluster.shutdown(); return True, None
        except Exception as e: return False, str(e)

def retourner_livre(emprunt_id):
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("SELECT livre_id FROM emprunts WHERE id=:1", (emprunt_id,))
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE emprunts SET statut='rendu',date_retour_reelle=SYSDATE WHERE id=:1", (emprunt_id,))
                cur.execute("UPDATE livres SET stock=stock+1 WHERE id=:1", (row[0],))
            conn.commit(); cur.close(); conn.close(); return True, None
        except Exception as e: return False, str(e)
    else:
        try:
            session, cluster = get_cassandra_session()
            session.execute("UPDATE emprunts SET statut='rendu',date_retour_reelle=%s WHERE id=%s",
                            (datetime.now().strftime('%Y-%m-%d'), int(emprunt_id)))
            cluster.shutdown(); return True, None
        except Exception as e: return False, str(e)

def get_stats():
    if ACTIVE_DB == 'oracle':
        try:
            conn = get_oracle_conn(); cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM etudiants"); nb_e = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM livres");    nb_l = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM emprunts WHERE statut='en_cours'"); nb_c = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM emprunts WHERE statut='retard'");   nb_r = cur.fetchone()[0]
            cur.close(); conn.close()
            return {'etudiants':nb_e,'livres':nb_l,'en_cours':nb_c,'retard':nb_r}
        except: return {'etudiants':0,'livres':0,'en_cours':0,'retard':0}
    else:
        try:
            session, cluster = get_cassandra_session()
            nb_e = len(list(session.execute("SELECT id FROM etudiants")))
            nb_l = len(list(session.execute("SELECT id FROM livres")))
            statuts = [r.statut for r in session.execute("SELECT statut FROM emprunts")]
            cluster.shutdown()
            return {'etudiants':nb_e,'livres':nb_l,
                    'en_cours':statuts.count('en_cours'),'retard':statuts.count('retard')}
        except: return {'etudiants':0,'livres':0,'en_cours':0,'retard':0}


# ________ROUTES________________________________

@app.route('/')
def index():
    return render_template('index.html', stats=get_stats(), active_db=ACTIVE_DB)

@app.route('/etudiants')
def etudiants():
    data, error = get_all_etudiants()
    return render_template('etudiants.html', etudiants=data, error=error, active_db=ACTIVE_DB)

@app.route('/etudiants/ajouter', methods=['GET','POST'])
def ajouter_etudiant():
    if request.method == 'POST':
        nom=request.form.get('nom','').strip()
        matricule=request.form.get('matricule','').strip()
        classe=request.form.get('classe','').strip()
        if not nom or not matricule or not classe:
            flash('Nom, matricule et classe sont obligatoires.','error')
        else:
            ok, err = add_etudiant(nom, matricule, classe)
            if ok: flash(f'Étudiant "{nom}" ajouté !','success'); return redirect(url_for('etudiants'))
            else:  flash(f'Erreur : {err}','error')
    return render_template('ajouter_etudiant.html', active_db=ACTIVE_DB)

@app.route('/etudiants/supprimer/<int:eid>')
def supprimer_etudiant(eid):
    ok, err = delete_etudiant(eid)
    flash('Étudiant supprimé.' if ok else f'Erreur : {err}', 'success' if ok else 'error')
    return redirect(url_for('etudiants'))

@app.route('/livres')
def livres():
    data, error = get_all_livres()
    return render_template('livres.html', livres=data, error=error, active_db=ACTIVE_DB)

@app.route('/livres/ajouter', methods=['GET','POST'])
def ajouter_livre():
    if request.method == 'POST':
        titre=request.form.get('titre','').strip(); auteur=request.form.get('auteur','').strip()
        genre=request.form.get('genre','').strip(); annee=request.form.get('annee',2024)
        stock=request.form.get('stock',1)
        if not titre or not auteur: flash('Titre et auteur obligatoires.','error')
        else:
            ok, err = add_livre(titre, auteur, genre, annee, stock)
            if ok: flash(f'Livre "{titre}" ajouté !','success'); return redirect(url_for('livres'))
            else:  flash(f'Erreur : {err}','error')
    return render_template('ajouter_livre.html', active_db=ACTIVE_DB)

@app.route('/livres/supprimer/<int:lid>')
def supprimer_livre(lid):
    ok, err = delete_livre(lid)
    flash('Livre supprimé.' if ok else f'Erreur : {err}', 'success' if ok else 'error')
    return redirect(url_for('livres'))

@app.route('/emprunts')
def emprunts():
    data, error = get_all_emprunts()
    return render_template('emprunts.html', emprunts=data, error=error, active_db=ACTIVE_DB)

@app.route('/emprunts/ajouter', methods=['GET','POST'])
def ajouter_emprunt():
    etudiants_list, _ = get_all_etudiants()
    livres_dispo = [l for l in get_all_livres()[0] if l['stock'] > 0]
    if request.method == 'POST':
        eid=request.form.get('etudiant_id'); lid=request.form.get('livre_id')
        drp=request.form.get('date_retour_prevue')
        if not eid or not lid or not drp: flash('Tous les champs sont obligatoires.','error')
        else:
            ok, err = add_emprunt(eid, lid, drp)
            if ok: flash('Emprunt enregistré !','success'); return redirect(url_for('emprunts'))
            else:  flash(f'Erreur : {err}','error')
    return render_template('ajouter_emprunt.html',
                           etudiants=etudiants_list, livres=livres_dispo, active_db=ACTIVE_DB)

@app.route('/emprunts/retour/<int:emprunt_id>')
def retour_livre(emprunt_id):
    ok, err = retourner_livre(emprunt_id)
    flash('Retour enregistré !' if ok else f'Erreur : {err}', 'success' if ok else 'error')
    return redirect(url_for('emprunts'))

@app.route('/migration')
def migration_page():
    return render_template('migration.html', active_db=ACTIVE_DB)

@app.route('/api/status')
def api_status():
    status = {'oracle':False,'cassandra':False,'active':ACTIVE_DB}
    try: conn=get_oracle_conn(); conn.close(); status['oracle']=True
    except: pass
    try: c=Cluster(['localhost'],port=9042); c.connect(); c.shutdown(); status['cassandra']=True
    except: pass
    return jsonify(status)

@app.route('/api/init_oracle')
def api_init_oracle():
    ok, msg = init_oracle()
    return jsonify({'success':ok,'message':msg})

@app.route('/api/init_cassandra')
def api_init_cassandra():
    ok, msg = init_cassandra()
    return jsonify({'success':ok,'message':msg})

if __name__ == '__main__':
    print(f"\n{'='*55}")
    print(f"  Bibliothèque Scolaire — Base active : {ACTIVE_DB.upper()}")
    print(f"  Pour changer : ACTIVE_DB=cassandra python app.py")
    print(f"{'='*55}\n")
    app.run(debug=True, host='0.0.0.0', port=5000)
