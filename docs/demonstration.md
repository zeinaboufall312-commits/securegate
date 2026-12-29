# Déroulé de la démonstration

Avant : `py -m app.web`, puis ouvrir http://127.0.0.1:5000
Compte : etudiant / Demo-etudiant-1. Faire la démonstration entre 6 h et 22 h (heure de Bamako).

| # | Action | Résultat | Exigence |
|---|---|---|---|
| 1 | pc-maison, ML | Accès | EF-01, EF-02 |
| 2 | inconnu, ML, saisir le code | OTP puis accès | EF-02, EF-04 |
| 3 | inconnu, FR | Refus et notification | EF-02 |
| 4 | Utilisateur inexistant | Message d'échec générique | ENF-02 |
| 5 | 5 mauvais mots de passe, puis le bon | Même message, compte verrouillé | EF-03, ENF-02 |
| 6 | Onglet Actions de GitHub | Tests au vert | |

Le verrouillage définitif et le déblocage par l'admin demandent plus de 30 minutes :
les montrer avec `py -m pytest -k deblocage -v`.

Limites à annoncer : données, SMS et géolocalisation simulés ; 3 codes OTP au plus par compte en 15 minutes.
