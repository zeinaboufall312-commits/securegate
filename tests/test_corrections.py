"""Non-régression des anomalies A-01 à A-07."""
import logging

import bcrypt

from app.web import creer_app
from tests.test_web import Horloge, connecter


def panne(*_):
    raise RuntimeError("panne")


def test_limite_des_codes():
    app = creer_app(Horloge())
    client = app.test_client()
    for _ in range(3):
        assert connecter(client, appareil="inconnu").status_code == 200
    assert connecter(client, appareil="inconnu").status_code == 401
    assert not app.codes


def test_mot_de_passe_trop_long():
    app = creer_app(Horloge())
    app.base.execute("UPDATE u SET hash=? WHERE nom='etudiant'",
                     (bcrypt.hashpw(b"a" * 72, bcrypt.gensalt(4)),))
    assert connecter(app.test_client(), mdp="a" * 72 + "z").status_code == 401


def test_journal_complet(caplog):
    caplog.set_level(logging.INFO)
    connecter(creer_app(Horloge()).test_client(), pays="FR")
    for champ in ("date=", "compte='etudiant'", "appareil=", "pays='FR'", "score=", "decision="):
        assert champ in caplog.text


def test_connexion_apres_deblocage():
    horloge = Horloge()
    app = creer_app(horloge)
    client, admin = app.test_client(), app.test_client()
    for _ in range(3):
        for _ in range(5):
            connecter(client, mdp="faux")
        horloge.t += 900
    connecter(admin, "admin", "Demo-admin-1", "pc-admin")
    admin.post("/admin/debloquer", data={"utilisateur": "etudiant"})
    assert "Accès autorisé" in connecter(client).get_data(as_text=True)


def test_panne_geolocalisation():
    app = creer_app(Horloge(), geolocaliser=panne)
    assert "Code demandé" in connecter(app.test_client()).get_data(as_text=True)


def test_panne_sms():
    app = creer_app(Horloge(), envoyer_sms=panne)
    assert connecter(app.test_client(), appareil="inconnu").status_code == 503
    assert not app.codes
