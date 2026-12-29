"""Modèle de score de risque (EF-01) : régression logistique."""
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split

from app.donnees import generer


def variables(appareil_connu, pays_habituel, heure, echecs_recents):
    heure_habituelle = int(6 <= heure <= 22)
    return [appareil_connu, pays_habituel, heure_habituelle, echecs_recents]


def entrainer():
    """Entraîne sur 70 % des données, garde 30 % comme jeu de test figé."""
    lignes = generer()
    x = [variables(*ligne[1:5]) for ligne in lignes]
    y = [ligne[5] for ligne in lignes]
    x_app, x_test, y_app, y_test = train_test_split(
        x, y, test_size=0.3, stratify=y, random_state=42)
    modele = LogisticRegression(class_weight="balanced").fit(x_app, y_app)
    return modele, x_test, y_test


def score(modele, appareil_connu, pays_habituel, heure, echecs_recents):
    ligne = variables(appareil_connu, pays_habituel, heure, echecs_recents)
    risque = round(100 * modele.predict_proba([ligne])[0][1])
    return encadrer(risque, appareil_connu, pays_habituel, heure, echecs_recents)


def encadrer(risque, appareil_connu, pays_habituel, heure, echecs_recents):
    """Borne le score du modèle dans la classe prévue par la table de décision."""
    points = (30 * (not appareil_connu) + 35 * (not pays_habituel)
              + 10 * (not 6 <= heure <= 22) + 30 * (echecs_recents >= 3))
    if points < 30:
        return min(risque, 29)
    if points < 70:
        return min(max(risque, 30), 69)
    return max(risque, 70)


def evaluer(modele, x_test, y_test):
    """Part (en %) des connexions envoyées vers chaque décision."""
    scores = [encadrer(round(100 * p[1]), x[0], x[1], 12 if x[2] else 3, x[3])
              for x, p in zip(x_test, modele.predict_proba(x_test))]
    resultat = {}
    for nom, classe in (("legitimes", 0), ("fraudes", 1)):
        groupe = [s for s, y in zip(scores, y_test) if y == classe]
        for decision, bas, haut in (("acces", 0, 29), ("otp", 30, 69),
                                    ("refus", 70, 100)):
            nombre = sum(bas <= s <= haut for s in groupe)
            resultat[f"{nom}_{decision}"] = round(100 * nombre / len(groupe), 1)
    return resultat


if __name__ == "__main__":
    for cle, valeur in evaluer(*entrainer()).items():
        print(f"{cle} : {valeur} %")
