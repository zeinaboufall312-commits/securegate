import logging
import statistics
import time

import pytest

from app.web import COMPTES, ECHEC, creer_app

MIDI = 1_798_372_800  # 27/12/2026 12:00 UTC
MDP = COMPTES["etudiant"][0]


class Horloge:
    def __init__(self):
        self.t = MIDI

    def __call__(self):
        return self.t


@pytest.fixture
def horloge():
    return Horloge()


@pytest.fixture
def app(horloge):
    return creer_app(horloge)


def connecter(client, nom="etudiant", mdp=MDP, appareil="pc-maison", pays="ML"):
    return client.post("/connexion", data={
        "utilisateur": nom, "mot_de_passe": mdp,
        "appareil": appareil, "pays": pays})


def test_accueil(app):
    assert app.test_client().get("/").status_code == 200


def test_contexte_habituel(app):
    assert "Accès autorisé" in connecter(app.test_client()).get_data(as_text=True)


def test_otp_puis_acces(app):
    client = app.test_client()
    reponse = connecter(client, appareil="inconnu")
    assert "Code demandé" in reponse.get_data(as_text=True)
    code = app.codes["etudiant"].code
    assert client.post("/otp", data={"code": "x"}).status_code == 401
    assert client.post("/otp", data={"code": code}).status_code == 200
    assert client.post("/otp", data={"code": code}).status_code == 401


@pytest.mark.parametrize("attente, essais", [(301, 0), (0, 3)])
def test_otp_expire_ou_bloque(app, horloge, attente, essais):
    client = app.test_client()
    connecter(client, appareil="inconnu")
    code = app.codes["etudiant"].code
    for _ in range(essais):
        client.post("/otp", data={"code": "x"})
    horloge.t += attente
    assert client.post("/otp", data={"code": code}).status_code == 401


def test_refus_et_notification(app, horloge):
    client = app.test_client()
    horloge.t += 15 * 3600  # 3 h du matin
    for _ in range(4):
        connecter(client, mdp="faux")
    assert connecter(client, appareil="inconnu", pays="FR").status_code == 403
    assert app.notifications


def test_pas_d_enumeration(app):
    client = app.test_client()
    connu = connecter(client, mdp="faux")
    inconnu = connecter(client, nom="personne", mdp="faux")
    assert (connu.status_code, connu.data) == (inconnu.status_code, inconnu.data)


def test_force_brute_puis_verrou(app):
    client = app.test_client()
    for _ in range(20):
        connecter(client, mdp="faux")
    reponse = connecter(client)
    assert reponse.status_code == 401
    assert ECHEC in reponse.get_data(as_text=True)


@pytest.mark.parametrize("charge", ["' OR '1'='1", "etudiant' --"])
def test_injection_sql(app, charge):
    assert connecter(app.test_client(), nom=charge, mdp=charge).status_code == 401


def test_mot_de_passe_hache(app):
    for (empreinte,) in app.base.execute("SELECT hash FROM u"):
        assert empreinte.startswith(b"$2b$")


def test_journaux_sans_secret(app, caplog):
    caplog.set_level(logging.INFO)
    connecter(app.test_client(), appareil="inconnu")
    connecter(app.test_client(), mdp="secret-saisi")
    assert caplog.records
    for secret in (MDP, "secret-saisi", app.codes["etudiant"].code):
        assert secret not in caplog.text


def test_deblocage_reserve_a_l_admin(app, horloge):
    client = app.test_client()
    for _ in range(3):
        for _ in range(5):
            connecter(client, mdp="faux")
        horloge.t += 900
    assert connecter(client).status_code == 401
    donnees = {"utilisateur": "etudiant"}
    assert client.post("/admin/debloquer", data=donnees).status_code == 403
    admin = app.test_client()
    horloge.t += 3600
    connecter(admin, "admin", COMPTES["admin"][0], "pc-admin")
    assert admin.post("/admin/debloquer", data=donnees).status_code == 200
    assert admin.post("/admin/debloquer", data=donnees).status_code == 400


def mesurer(client, nom, mdp):
    durees = []
    for _ in range(20):
        debut = time.perf_counter()
        connecter(client, nom, mdp)
        durees.append(time.perf_counter() - debut)
    return sorted(durees)


def test_temps_de_reponse(app):
    client = app.test_client()
    existant = mesurer(client, "etudiant", MDP)
    absent = mesurer(client, "personne", "faux")
    assert existant[18] < 0.3 and absent[18] < 0.3  # 95 % sous 300 ms
    ecart = abs(statistics.median(existant) - statistics.median(absent))
    assert ecart < 0.05
