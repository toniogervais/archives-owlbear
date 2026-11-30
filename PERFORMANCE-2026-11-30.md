# Optimisations internes — 30 novembre 2026

Versions : Archives 4.73.1, Compendium SR6 1.4.6, Calibrateur 3.8.1. Battle Map Studio 6.8.2 et Atelier Astral 1.6.1 sont publiés depuis leur dépôt Sites existant.

Les adresses d’installation, identifiants des outils, fonctions, options, scènes et données restent conservés. Actualiser la salle avec Ctrl+Maj+R après publication, sur le poste MJ et les appareils des joueurs. Aucun réglage de qualité, nombre de particules, résolution, durée de fondu ou fréquence active d’animation n’est réduit.

## Archives

Les événements locaux Owlbear contiennent les objets de toutes les extensions, y compris à chaque image des effets BMS/Astral. La synchronisation vérifie maintenant si les marqueurs, l’aspect ou la pose de ses propres éléments ont changé avant de relancer ses traitements. Les métadonnées des autres extensions ne déclenchent plus la lecture de ses placements privés. Les menus des fiches et de visibilité réagissent aux changements de rôle, pas à chaque sélection de pion. La passerelle de présentation conserve sa session lors d’une sélection ordinaire.

Les contrôles couvrent 1 000 événements d’animation étrangers ignorés, puis le déplacement, le Show/Hide, le nom, la nouvelle version d’un token et sa suppression toujours détectés ; 200 sélections ne relisent plus le rôle pour chaque menu, et la perte/reprise du rôle MJ retire/recrée toujours le menu. Les contrôles de confidentialité, transferts, sauvegardes, images, médias, SoundShow et synchronisation existants restent exécutés.

## Compendium

Collation française réutilisée, classement et mots de recherche conservés en mémoire avec invalidation des entrées modifiées ; moins de copies de listes et de mises à jour du panier lors d’une sélection Owlbear. Les résultats, leur ordre, les corrections de fautes, les catégories, les pages et les fiches sont comparés à l’implémentation 1.4.5. Les descriptions, livres et illustrations ne sont pas modifiés.

Mesure reproductible de 36 recherches répétées, cinq séries, sur 4 414 entrées : résultats bruts dans `shadowrun/tests/performance-results.json`, script `shadowrun/tests/benchmark-performance.mjs`. Ce temps de calcul Node n’est pas un résultat de FPS ni une mesure sur un PC peu puissant.

## Calibrateur

Les modèles graphiques des croix, traits et texte sont réutilisés ; les événements identiques ne réécrivent pas les mêmes repères. Les coordonnées continuent de suivre le dernier point reçu. La géométrie utilise le chemin rapide autorisé ; le texte et les styles utilisent les mises à jour normales nécessaires à leur affichage. Le texte de mesure, les deux croix, le contour final, le calibrage, la caméra et l’annulation sont conservés.

Le test envoie 100 positions successives sans reconstruire les modèles, vérifie le dernier point, le texte exact de la mesure, les 10 traits pendant la mesure, les 14 traits après validation et leur effacement. Les opérations de calibrage, de récupération et d’annulation ne sont pas réécrites.

## Validation et limites

`npm test` : 301 tests réussis, puis vérification syntaxique. `npm run test:sr6` : 82 tests réussis. Contrôle Chrome du Compendium : chargement, recherche Ares Predator et ouverture de sa fiche avec catégorie, caractéristiques et références. BMS/Astral : 94 tests dans leur dépôt ; contrôles Chrome avec SDK réel et hôtes de scène simulés.

Aucune salle Owlbear authentifiée, tablette Android réelle ou machine utilisateur peu puissante n’a été mesurée. Le gain dépend de la scène, du GPU, de la mémoire et des effets cumulés. Les effets complexes couvrant tout l’écran conservent leur coût graphique. L’objectif est de supprimer les calculs, copies et communications inutiles en conservant les résultats ; aucune fluidité universelle n’est annoncée.

Les tests de navigateur historiques utilisent désormais le numéro de publication courant, le redimensionnement direct des cellules et le token natif Hide introduits par les versions précédentes. Le vérificateur de publication refait une lecture distincte à chaque essai, afin qu’une réponse CDN reçue avant la fin du déploiement ne soit pas réutilisée pour tous les essais. Ces adaptations ne modifient pas les fonctions de l’application.

La suite globale historique de navigation n’est pas entièrement verte : certains anciens parcours restent en échec, notamment des attentes de tokens locaux datant d’avant le passage aux tokens natifs Hide. Ces parcours ne sont pas comptés parmi les 477 contrôles ciblés réussis (301 + 82 + 94). Les parcours actuels Hide/Show, fiches/PV, navigation des joueurs, images entières, sauvegardes et publication réussissent. Les compilations Windows du connecteur restent distinctes de cette optimisation des extensions web.
