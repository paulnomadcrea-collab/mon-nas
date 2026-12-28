# Mon NAS

Transforme un ancien Mac en NAS : tableau de bord web, fichiers, plusieurs disques, corbeille et mises à jour.

- `mon-nas/` : le serveur, à installer sur le Mac qui sert de NAS (macOS 12 ou plus récent, Python 3.7+). `bash mon-nas/installer.sh`
- `mon-nas-mac/` : l'app facultative pour le Mac de tous les jours (macOS 13 ou plus récent). `bash mon-nas-mac/installer.sh`
- `versions/` et `version.json` : ce que le NAS consulte pour ses mises à jour.

Ce dépôt ne contient ni fichiers personnels, ni mot de passe, ni adresse de NAS.

## Liens de partage

Désactivés par défaut. Un second serveur, séparé du tableau de bord, remet un fichier précis à qui possède le lien et son mot
de passe. Il n'est exposé (Tailscale Funnel, port 8443) que tant qu'un lien est valable. Le tableau de bord n'est jamais public.

## Mises à jour

Le NAS lit `version.json` une fois par jour et signale une nouvelle version. Il ne l'installe que si son propriétaire saisit
le mot de passe du NAS et le code de contrôle du paquet, transmis en dehors de GitHub. Un accès à ce dépôt ne suffit donc pas
pour installer un programme sur le NAS.

Police : [Outfit](https://github.com/Outfitio/Outfit-Fonts), licence SIL Open Font 1.1.
