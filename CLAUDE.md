# Publier une version de Mon NAS

1. Modifier `mon-nas/`, puis augmenter `VERSION` dans `mon-nas/serveur.py`. Python 3.7, bibliothèque standard seulement.
2. Tester pour de vrai : démarrage, envoi et lecture de fichiers, interface sur ordinateur et téléphone.
3. Lancer `python3 outils/publier.py "Nouveauté" "Autre nouveauté"`, puis pousser sur `main`.
4. Donner le lien de mise à jour (`<adresse du NAS>/#/maj/<version>/<code>`) au propriétaire du NAS dans la conversation, et nulle part ailleurs.

Règles de sécurité, à ne pas assouplir :
- ne jamais écrire un code de contrôle ou un lien de mise à jour dans ce dépôt (fichier, commit, notes, issue) ;
- ne jamais remplacer un paquet déjà publié : publier un nouveau numéro ;
- le serveur des liens de partage (`RequetePublique`) est visible depuis Internet : n'y ajouter aucune route du tableau de bord ;
- une galerie ne montre que la liste figée à sa création ou à son actualisation, et ses aperçus ne contiennent aucune métadonnée ;
- le NAS n'installe rien sans mot de passe et sans code ;
- ce dépôt est public : aucune adresse, aucun nom de machine, aucun mot de passe.
