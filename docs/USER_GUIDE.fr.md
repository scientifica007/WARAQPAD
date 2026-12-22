# WARAQPAD · Guide pratique

## Agrandir la liste de tâches

Cliquez sur l’icône à deux volets en haut de la note ou appuyez sur **Ctrl+Maj+L**. Dans **Disposition et tâches**, choisissez **Tâches seules**. La liste occupe tout l’espace sous le titre. Rouvrez ce menu pour retrouver le texte. Chaque note mémorise sa disposition.

- **Texte seul** masque les tâches sans les supprimer.
- Les nouvelles notes utilisent la **disposition intelligente** par défaut. Elle privilégie les tâches si le texte est vide et donne tout l’espace au texte sans tâches. Elle s’adapte à la largeur, aux changements de liste et lorsque vous quittez le texte.
- **Classique** conserve la présentation de RC1 après la mise à niveau.
- **Séparation réglable** permet de remonter le séparateur pour agrandir la liste ou de le descendre pour agrandir le texte.
- Placez les **tâches à droite ou à gauche** du texte. Sous 470 pixels de largeur, les tâches passent sous le texte jusqu’à ce que vous élargissiez la note.

Déplacer le séparateur en mode intelligent active le réglage manuel. Choisissez **Réinitialiser la séparation** pour le recentrer ou **Disposition intelligente** pour reprendre le réglage automatique.

## Écrire et organiser

**Ctrl+N** crée une note. Le titre est facultatif et l’enregistrement automatique. **Apparence** règle les couleurs et la taille du texte.

| Raccourci | Action |
|---|---|
| Ctrl+I | Priorité, groupe et étiquettes séparées par des virgules |
| Ctrl+D | Dupliquer sans le rappel |
| Ctrl+L / Ctrl+H | Ajouter ou retirer les puces / afficher ou masquer la barre d’outils |
| Ctrl+T | Ajouter une tâche. En mode texte seul, réactive la disposition intelligente. |
| Entrée / Maj+Entrée dans une tâche | Ajouter une tâche après la saisie / insérer un saut de ligne |
| Ctrl+↑ / Ctrl+↓ | Passer à la tâche précédente ou suivante |
| Ctrl+Espace | Cocher ou décocher |
| Alt+↑ / Alt+↓ | Déplacer la tâche en ordre manuel |

Les lignes longues se replient automatiquement. **Détails de la tâche** propose les boutons de déplacement, la priorité et l’échéance (`AAAA-MM-JJ`). Le compteur indique les tâches terminées sur le total. Masquez-les sans perdre leur date de réalisation. Dans **Trier les tâches**, choisissez l’état, la priorité ou l’échéance. **Ordre manuel** rétablit votre classement.

## Retrouver les notes et recevoir les rappels

**Ctrl+W** masque la note. Ouvrez le gestionnaire avec **Ctrl+M**, puis choisissez **Masquées**. Utilisez **Ctrl+F** pour rechercher et **Ctrl+E** pour sélectionner plusieurs notes. **Restaurer** renvoie une note de la corbeille dans **Masquées**. Fermer le gestionnaire laisse les notes ouvertes.

Une échéance seule ne déclenche aucune alerte. **Ctrl+R** règle la date, l’heure locale et la répétition. Dans **Rappels en attente**, cliquez sur **Consulter**. **Ouvrir** ou **Ignorer** clôt le rappel ou programme l’occurrence suivante. Un report de dix minutes conserve l’horaire habituel. Fermer la bannière GNOME laisse le rappel en attente. Ouvrez-le, reportez-le ou ignorez-le dans WARAQPAD pour passer au suivant.

Les rappels restent actifs fenêtres fermées, sauf pour les notes archivées ou à la corbeille. **Ctrl+Q** quitte l’application et suspend les alertes jusqu’au prochain lancement. Les rappels manqués réapparaissent alors. Après installation, activez le démarrage à l’ouverture de session dans **Préférences**. Relancez l’application après avoir changé la langue.

## Fenêtres GNOME

Sous Wayland, WARAQPAD mémorise les dimensions. GNOME décide du placement. [Déplacez ou redimensionnez la note](https://help.gnome.org/gnome-help/shell-windows-states.html) par son en-tête ou ses bords. **Super+Maj+Page haut/bas** [change d’espace de travail](https://help.gnome.org/gnome-help/shell-workspaces-movewindow.html). Essayez **Alt+Espace** pour garder la note au premier plan ou sur tous les espaces si possible.

## Sauvegardes et diagnostic

Dans le gestionnaire, **Créer une sauvegarde locale** écrit un fichier SQLite dans `$XDG_DATA_HOME/waraqpad/backups/`, par défaut `~/.local/share/waraqpad/backups/`. Les sauvegardes automatiques sont désactivées au départ. Dans **Préférences**, choisissez une fréquence quotidienne ou hebdomadaire et conservez 1 à 30 copies, 7 par défaut. Cette limite épargne les copies manuelles et la [sauvegarde protégée avant migration](MIGRATION.md).

Restaurer une sauvegarde ou importer du JSON **ajoute des copies** sans écraser vos notes. Les copies des notes visibles sont masquées. Des rappels peuvent se déclencher en double. Choisissez un nom inédit pour chaque export et protégez les fichiers non chiffrés. Si l’état d’une tâche et sa date d’achèvement se contredisent, l’import JSON est refusé en totalité. Conservez l’original et vérifiez une copie selon les [règles du format](MIGRATION.md). [Limites des transferts](KNOWN_LIMITATIONS.md).

Le menu du gestionnaire propose un diagnostic ponctuel et une **Session de test** (WTSR). L’enregistrement local est désactivé par défaut. Démarrez-le, reproduisez le problème, arrêtez-le puis exportez le rapport séparément ou effacez la session. Aucun texte ni aucune frappe ne sont enregistrés. Aucun envoi automatique.

## Terminal

Avec `waraqpad`, utilisez `--new` pour créer une note, `--manager` pour ouvrir le gestionnaire, `--background` pour rétablir notes visibles et rappels, ou `--version`. **Attention**, `--erase-data` efface les données locales et les sauvegardes gérées après confirmation.
