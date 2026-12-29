"""Page de connexion de démonstration. SMS et géolocalisation simulés."""
import logging
import secrets
import sqlite3
import time

import bcrypt
from flask import Flask, render_template_string, request, session

from app.decision import ACCES, OTP, decider_acces
from app.modele import entrainer, score
from app.otp import MAX_ESSAIS, Otp
from app.verrouillage import Compte, TransitionInterdite

journal = logging.getLogger("securegate")

ECHEC = "Connexion impossible. Vérifiez vos identifiants ou réessayez plus tard."
# Comptes fictifs de démonstration : nom -> (mot de passe, appareil, pays)
COMPTES = {
    "etudiant": ("Demo-etudiant-1", "pc-maison", "ML"),
    "admin": ("Demo-admin-1", "pc-admin", "ML"),
}

PAGE = """<!doctype html><meta charset="utf-8"><title>SecureGate</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<h1>SecureGate</h1><p><b>{{ message }}</b></p>
{% if vue == "connexion" %}
<form method="post" action="/connexion">
<p>Utilisateur <input name="utilisateur"></p>
<p>Mot de passe <input name="mot_de_passe" type="password"></p>
<p>Appareil (simulé) <select name="appareil">
<option>pc-maison</option><option>pc-admin</option><option>inconnu</option></select></p>
<p>Pays (simulé) <select name="pays"><option>ML</option><option>FR</option></select></p>
<button>Se connecter</button></form>
{% elif vue == "otp" %}
<p>Téléphone simulé, SMS reçu : {{ sms }}</p>
<form method="post" action="/otp"><input name="code"><button>Valider</button></form>
{% elif vue == "admin" %}
<form method="post" action="/admin/debloquer">
<p>Compte à débloquer <input name="utilisateur"><button>Débloquer</button></p></form>
{% endif %}
<p><a href="/">Retour</a></p>"""


MAX_CODES = 3  # codes OTP demandables par compte en 15 minutes


def creer_app(horloge=time.time, geolocaliser=None, envoyer_sms=None):
    app = Flask(__name__)
    app.secret_key = secrets.token_hex()
    base = sqlite3.connect(":memory:", check_same_thread=False)
    base.execute("CREATE TABLE u (nom TEXT PRIMARY KEY, hash BLOB, "
                 "appareil TEXT, pays TEXT)")
    for nom, (mdp, appareil, pays) in COMPTES.items():
        empreinte = bcrypt.hashpw(mdp.encode(), bcrypt.gensalt(10))
        base.execute("INSERT INTO u VALUES (?, ?, ?, ?)",
                     (nom, empreinte, appareil, pays))
    leurre = bcrypt.hashpw(b"leurre", bcrypt.gensalt(10))
    modele = entrainer()[0]
    comptes = {nom: Compte() for nom in COMPTES}
    echecs = {nom: [] for nom in COMPTES}
    codes = {}
    demandes = {nom: [] for nom in COMPTES}
    app.notifications = []
    app.base, app.codes = base, codes

    def page(message="", vue="connexion", statut=200, **autres):
        return render_template_string(PAGE, message=message, vue=vue,
                                      **autres), statut

    @app.get("/")
    def accueil():
        return page()

    @app.post("/connexion")
    def connexion():
        session.clear()
        nom = request.form.get("utilisateur", "")
        secret = request.form.get("mot_de_passe", "").encode()
        appareil = request.form.get("appareil", "")
        pays = request.form.get("pays", "")
        ligne = base.execute("SELECT hash, appareil, pays FROM u WHERE nom = ?",
                             (nom,)).fetchone()
        # Même travail que le compte existe ou non (pas d'énumération)
        correct = (bcrypt.checkpw(secret[:72], ligne[0] if ligne else leurre)
                   and len(secret) <= 72)
        maintenant = horloge()
        def noter(decision, risque=None):
            date = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(maintenant))
            journal.info("date=%s compte=%r appareil=%r pays=%r score=%s decision=%s",
                         date, nom, appareil, pays, risque, decision)

        if not ligne:
            noter("echec")
            return page(ECHEC, statut=401)
        compte = comptes[nom]
        if not correct:
            compte.echec(maintenant)
            echecs[nom].append(maintenant)
            noter("echec")
            return page(ECHEC, statut=401)
        try:
            compte.succes(maintenant)
        except TransitionInterdite:
            noter("compte_verrouille")
            return page(ECHEC, statut=401)
        recents = sum(maintenant - t < 3600 for t in echecs[nom])
        risque = None
        try:
            if geolocaliser:
                pays = geolocaliser(pays)
            risque = score(modele, int(appareil == ligne[1]), int(pays == ligne[2]),
                           time.gmtime(maintenant).tm_hour, min(recents, 5))
            decision = decider_acces(risque)
        except Exception:  # panne géolocalisation ou modèle : OTP, jamais d'accès direct
            decision = OTP
        noter(decision, risque)
        if decision == ACCES:
            session["utilisateur"] = nom
            return page(f"Accès autorisé (score {risque})",
                        vue="admin" if nom == "admin" else "fin")
        if decision == OTP:
            demandes[nom] = [t for t in demandes[nom] if maintenant - t < 900]
            if len(demandes[nom]) >= MAX_CODES:
                codes.pop(nom, None)
                noter("otp_limite", risque)
                return page(ECHEC, statut=401)
            demandes[nom].append(maintenant)
            code = Otp(maintenant)
            try:
                if envoyer_sms:
                    envoyer_sms(nom, code.code)
            except Exception:
                noter("sms_indisponible", risque)
                return page("SMS indisponible. Réessayez plus tard.", statut=503)
            session["attente"] = nom
            codes[nom] = code
            return page(f"Code demandé (score {risque})", vue="otp",
                        sms=codes[nom].code)
        app.notifications.append(f"Connexion refusée sur le compte {nom} le "
                                 f"{time.strftime('%d/%m/%Y %H:%M', time.gmtime(maintenant))} UTC, pays {pays}")
        return page(f"Accès refusé (score {risque}). Une notification est envoyée.",
                    vue="fin", statut=403)

    @app.post("/otp")
    def verifier_otp():
        nom = session.get("attente")
        otp = codes.get(nom)
        if not otp:
            return page(ECHEC, statut=401)
        if otp.verifier(request.form.get("code", ""), horloge()):
            del codes[nom]
            demandes[nom].clear()
            session.clear()
            session["utilisateur"] = nom
            return page("Accès autorisé",
                        vue="admin" if nom == "admin" else "fin")
        if otp.essais >= MAX_ESSAIS or horloge() - otp.cree_a > 300:
            del codes[nom]
            return page("Code expiré ou bloqué. Reconnectez-vous.", statut=401)
        return page("Code incorrect", vue="otp", statut=401, sms=otp.code)

    @app.post("/admin/debloquer")
    def debloquer():
        if session.get("utilisateur") != "admin":
            return page("Accès interdit", statut=403)
        compte = comptes.get(request.form.get("utilisateur", ""))
        try:
            if compte is None:
                raise TransitionInterdite()
            compte.debloquer(par_admin=True)
            cible = request.form["utilisateur"]
            echecs[cible].clear()
            demandes[cible].clear()
            journal.info("date=%s compte=%r action=deverrouillage par=%r",
                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(horloge())),
                         cible, session["utilisateur"])
        except TransitionInterdite:
            return page("Déblocage impossible", vue="admin", statut=400)
        return page("Compte débloqué", vue="admin")

    return app


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    creer_app().run(port=5000)
